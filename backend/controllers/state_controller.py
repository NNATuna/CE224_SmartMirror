"""Shared mirror state, assistant status and speech completion.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import math
import random
import time
from typing import Dict, List, Optional
from uuid import uuid4

from backend.controllers.request_session import current_request
from backend.utils.execution import run_blocking, setting, WorkTimeout, ServiceBusy


class StateControllerMixin:
    """Shared mirror state, assistant status and speech completion."""

    async def set_state(self, state: int, text: Optional[str] = None, sub_state: Optional[str] = None):
        """Chuyển trạng thái hệ thống: State 0 (Ngủ), State 1 (Active)"""
        self._ensure_current_request()
        self.current_state = int(state)
        if sub_state:
            self.current_sub_state = sub_state
        if self.current_state == 0:
            await self.stop_music()
        payload = {"state": self.current_state}
        if text:
            payload["text"] = text
        if sub_state:
            payload["subState"] = sub_state
        await self.broadcast(payload)

        # Điều khiển nguồn màn hình phần cứng thực tế (DPMS)
        if self.display:
            target = self.current_state
            try:
                await run_blocking(self.display.turn_off if target == 0 else self.display.turn_on,
                                   key='display', timeout=setting('DISPLAY_TIMEOUT', 5))
            except (WorkTimeout, ServiceBusy):
                print('[Display] Operation timed out or busy')

        print(f"[-> System] Chuyển sang State {self.current_state}")

    async def set_sleep(self):
        """State 0: Ngủ (Standby - Màn hình tắt đen hoàn toàn, ẩn toàn bộ widget)"""
        self.current_sub_state = "idle"
        if self.photo_mode_active:
            await self.cancel_photo_mode()
        await self.set_state(0)

    async def set_active(self):
        """State 1: Thức (Active - Hiện toàn bộ Widget tĩnh 4 góc)"""
        self.current_sub_state = "idle"
        await self.set_state(1, sub_state="idle")

    async def ai_listen(self, prompt: str = "Đang lắng nghe...", timeout_sec: float = 7.0, preserve_audio: bool = False):
        """Kích hoạt trạng thái Lắng nghe ở BOTTOM_BAR với cơ chế tự động thoát (Timeout)"""
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            if self._listen_timeout_task is not asyncio.current_task():
                self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

        await self.pause_music_for_voice()
        if self.mic and hasattr(self.mic, "start_listening"):
            if preserve_audio and getattr(self.mic, 'is_listening_for_command', False):
                self.mic.listen_timeout = timeout_sec
                timeout_sec = max(0.1, timeout_sec - (time.time() - self.mic.listen_start_time))
            else:
                self.mic.start_listening(timeout_sec=timeout_sec)

        self.current_state = 1
        self.current_sub_state = "listening"
        await self.broadcast({
            "action": "LISTEN",
            "text": prompt
        })
        print(f"[-> Assistant] Bắt đầu nghe: '{prompt}' (Tự động trở về sau {timeout_sec:.0f}s nếu không có lệnh)")

        # Tạo worker đếm ngược tự động quay về trạng thái Idle nếu người dùng không nói gì
        async def _listen_timeout_worker():
            try:
                await asyncio.sleep(timeout_sec)
                if self.current_sub_state == "listening":
                    print("[⏱️ Timeout] Người dùng không ra lệnh, trợ lý tự động chuyển về trạng thái Sẵn sàng.")
                    if self.mic and hasattr(self.mic, "is_listening_for_command"):
                        self.mic.is_listening_for_command = not getattr(self.mic, "enable_wakeword", True)
                    await self.ai_idle()
            except asyncio.CancelledError:
                pass

        if self._loop and self._loop.is_running():
            self._listen_timeout_task = self._loop.create_task(_listen_timeout_worker())
        else:
            self._listen_timeout_task = asyncio.create_task(_listen_timeout_worker())

    async def send_amplitude(self, value: float):
        """Bắn biên độ âm lượng (0.0 đến 1.0) làm sóng Siri ở BOTTOM_BAR rung động"""
        val = max(0.0, min(1.0, float(value)))
        await self.broadcast({
            "type": "amplitude",
            "value": round(val, 3)
        })

    def _ensure_current_request(self):
        session = current_request.get()
        if session and (session.cancelled.is_set() or self._request is not session):
            raise asyncio.CancelledError

    def _cancel_current_request(self):
        session = self._request
        if session:
            session.cancelled.set()
            session.cancellation_signal.set()
            for task in list(session.tasks):
                if task is not asyncio.current_task() and not task.done():
                    task.cancel()
            if session.task and session.task is not asyncio.current_task() and not session.task.done():
                session.task.cancel()
        self._speech_id = None
        if self.tts:
            self.tts.stop()
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            if self._listen_timeout_task is not asyncio.current_task():
                self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

    async def _send_tts_amplitude(self, value, speech_id):
        if speech_id and speech_id == self._speech_id:
            await self.broadcast({"type": "amplitude", "value": round(value, 3),
                                  "speech_id": speech_id})

    async def _start_speech(self, text=None, streaming=False):
        self._ensure_current_request()
        speech_id = uuid4().hex
        self._speech_id = speech_id
        request = self._request
        self.current_state = 1
        self.current_sub_state = "speaking"
        await self.pause_music_for_voice()
        await self.broadcast({"action": "TTS_STARTED", "speech_id": speech_id,
                              "state": 1, "subState": "speaking"})
        self._ensure_current_request()
        loop = asyncio.get_running_loop()

        def on_event(status):
            if status == 'player_started':
                if request and hasattr(self, 'metrics'):
                    self.metrics.mark(request.request_id, 'tts_player_started')
                return
            if status != "started" and not loop.is_closed():
                asyncio.run_coroutine_threadsafe(
                    self._handle_tts_finished(speech_id, request, status), loop)

        if not self.tts:
            await self._handle_tts_finished(speech_id, request, "skipped")
            return None
        try:
            if streaming:
                return self.tts.start_streaming_speech(on_event=on_event)
            return self.tts.speak(text or "", wait=False, on_event=on_event)
        except Exception:
            await self._handle_tts_finished(speech_id, request, "error")
            return None

    async def _speak_response(self, text):
        return await self._start_speech(text=text)

    async def _handle_tts_finished(self, speech_id, request, status="finished"):
        if speech_id != self._speech_id or (request and
                (request.cancelled.is_set() or request is not self._request)):
            return
        self._trace('tts_' + status, 'tts_error' if status == 'error' else None)
        self._speech_id = None
        if self.current_sub_state == "speaking":
            self.current_sub_state = "idle"
        await self.send_amplitude(0.0)
        await self.broadcast({"action": "TTS_ERROR" if status == "error" else "TTS_FINISHED",
                              "speech_id": speech_id, "status": status,
                              "request_id": request.request_id if request else None,
                              "state": self.current_state, "subState": self.current_sub_state})
        await self.resume_music_after_voice()

    async def stop_speaking(self):
        """Cancel generation, routing, playback and listening timeout together."""
        token = current_request.set(None)
        try:
            self._cancel_current_request()
            self.current_sub_state = "idle"
            await self.send_amplitude(0.0)
            if self.photo_mode_active:
                await self.cancel_photo_mode(speak=False)
            await self.broadcast({"action": "STOP_SPEAKING", "subState": "idle"})
            await self.resume_music_after_voice()
        finally:
            current_request.reset(token)

    async def ai_think(self, prompt: str = "Đang xử lý câu hỏi..."):
        """Trợ lý đang suy nghĩ ở BOTTOM_BAR"""
        self._ensure_current_request()
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            if self._listen_timeout_task is not asyncio.current_task():
                self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

        self.current_state = 1
        self.current_sub_state = "thinking"
        await self.pause_music_for_voice()
        await self.broadcast({
            "action": "THINK",
            "text": prompt
        })
        print(f"[-> Assistant] Đang xử lý: '{prompt}'")

    async def ai_idle(self):
        """Trợ lý trở về trạng thái nghỉ (Ẩn tất cả popup ở MIDDLE_CENTER)"""
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            if self._listen_timeout_task is not asyncio.current_task():
                self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

        self.current_state = 1
        self.current_sub_state = "idle"
        await self.broadcast({
            "action": "IDLE"
        })
        await self.resume_music_after_voice()
        print("[-> Assistant] Trở về trạng thái Idle")

    async def ai_speak(self, text: str):
        """
        ACTION 'NONE': Hội thoại AI thông thường
        Xuất hiện BONG BÓNG THỦY TINH ở [MIDDLE_CENTER] với hiệu ứng gõ chữ typewriter.
        """
        self._ensure_current_request()
        if self._request: self._request.presentation = {'kind': 'reply', 'text': str(text)[-32768:]}
        self.current_state = 1
        self.current_sub_state = "speaking"
        await self.broadcast({
            "action": "NONE",
            "response_text": text
        })
        print(f"[-> Action NONE] Bong bóng thủy tinh: '{text}'")
        await self._speak_response(text)

    async def update_smart_home(self, devices: List[Dict[str, str]], response_text: Optional[str] = None):
        """
        ACTION 'SMART_HOME':
        Cập nhật Trạng thái SmartHome ở [BOTTOM_RIGHT].
        """
        from backend.services.smart_home import create_adapter
        try:
            adapter = getattr(self, 'device_adapter', None) or create_adapter()
            self.device_adapter = adapter
            payload = await run_blocking(adapter.apply, devices, key='smart_home', timeout=6)
        except Exception:
            payload = {'status': 'unavailable', 'devices': [],
                       'response_text': 'Chưa kết nối được thiết bị nhà thông minh.'}
        self._ensure_current_request()
        payload = dict(payload, action='SMART_HOME')
        self._smart_home = payload
        self.current_state = 1
        await self.broadcast(payload)
        await self._speak_response(payload['response_text'])
        return payload

    async def stream_voice_simulation(self, duration_sec: float = 4.0, base: float = 0.45, noise: float = 0.55):
        """Giả lập biên độ âm thanh giọng nói rung sóng Siri ở BOTTOM_BAR khi không bật micro"""
        start_time = time.time()
        while time.time() - start_time < duration_sec:
            elapsed_ms = (time.time() - start_time) * 1000.0
            if random.random() < 0.08:
                amp = random.random() * 0.08
            else:
                w1 = math.sin(elapsed_ms / 130.0) * 0.28
                w2 = math.sin(elapsed_ms / 50.0) * 0.16
                jitter = (random.random() - 0.5) * noise
                amp = max(0.0, min(1.0, base + w1 + w2 + jitter))

            await self.send_amplitude(amp)
            await asyncio.sleep(0.065)
