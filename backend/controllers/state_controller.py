"""Shared mirror state, assistant status and speech completion.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import math
import random
import time
from typing import Dict, List, Optional


class StateControllerMixin:
    """Shared mirror state, assistant status and speech completion."""

    async def set_state(self, state: int, text: Optional[str] = None, sub_state: Optional[str] = None):
        """Chuyển trạng thái hệ thống: State 0 (Ngủ), State 1 (Active)"""
        self.current_state = int(state)
        if sub_state:
            self.current_sub_state = sub_state
        payload = {"state": self.current_state}
        if text:
            payload["text"] = text
        if sub_state:
            payload["subState"] = sub_state
        await self.broadcast(payload)

        # Điều khiển nguồn màn hình phần cứng thực tế (DPMS)
        if self.display:
            if self.current_state == 0:
                self.display.turn_off()
            else:
                self.display.turn_on()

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

    async def ai_listen(self, prompt: str = "Đang lắng nghe...", timeout_sec: float = 7.0):
        """Kích hoạt trạng thái Lắng nghe ở BOTTOM_BAR với cơ chế tự động thoát (Timeout)"""
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

        if self.mic and hasattr(self.mic, "start_listening"):
            self.mic.start_listening(timeout_sec=timeout_sec)

        self.current_state = 1
        self.current_sub_state = "listening"
        await self.broadcast({
            "action": "LISTEN",
            "text": prompt,
            "pause_music": True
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

    def _create_tts_finish_callback(self):
        """Tạo callback an toàn đa luồng báo cho Server khi TTS hoàn tất câu nói"""
        def _cb():
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self._handle_tts_finished(), self._loop)
        return _cb

    async def _handle_tts_finished(self):
        """Khôi phục trạng thái giao diện sau khi trợ lý đọc xong câu trả lời"""
        if self.current_sub_state == "speaking":
            self.current_sub_state = "idle"
            await self.send_amplitude(0.0)
            await self.broadcast({
                "subState": "idle"
            })

    async def stop_speaking(self):
        """Cắt lời trợ lý ngay lập tức (Barge-in / Interruption) qua UI, Phím tắt hoặc Giọng nói"""
        print("[⚡ BARGE-IN] Cắt lời trợ lý thành công. Khôi phục trạng thái sẵn sàng.")
        if self.tts:
            self.tts.stop()
        self.current_sub_state = "idle"
        await self.send_amplitude(0.0)
        if self.photo_mode_active:
            await self.cancel_photo_mode(speak=False)
        await self.broadcast({
            "action": "STOP_SPEAKING",
            "subState": "idle"
        })

    async def ai_think(self, prompt: str = "Đang xử lý câu hỏi..."):
        """Trợ lý đang suy nghĩ ở BOTTOM_BAR"""
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

        self.current_state = 1
        self.current_sub_state = "thinking"
        await self.broadcast({
            "action": "THINK",
            "text": prompt
        })
        print(f"[-> Assistant] Đang xử lý: '{prompt}'")

    async def ai_idle(self):
        """Trợ lý trở về trạng thái nghỉ (Ẩn tất cả popup ở MIDDLE_CENTER)"""
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

        self.current_state = 1
        self.current_sub_state = "idle"
        await self.broadcast({
            "action": "IDLE"
        })
        print("[-> Assistant] Trở về trạng thái Idle")

    async def ai_speak(self, text: str):
        """
        ACTION 'NONE': Hội thoại AI thông thường
        Xuất hiện BONG BÓNG THỦY TINH ở [MIDDLE_CENTER] với hiệu ứng gõ chữ typewriter.
        """
        self.current_state = 1
        self.current_sub_state = "speaking"
        await self.broadcast({
            "action": "NONE",
            "response_text": text
        })
        print(f"[-> Action NONE] Bong bóng thủy tinh: '{text}'")
        if self.tts and text:
            self.tts.speak(text, wait=False, on_finish=self._create_tts_finish_callback())

    async def update_smart_home(self, devices: List[Dict[str, str]], response_text: Optional[str] = None):
        """
        ACTION 'SMART_HOME':
        Cập nhật Trạng thái SmartHome ở [BOTTOM_RIGHT].
        """
        self.current_state = 1
        payload = {
            "action": "SMART_HOME",
            "devices": devices
        }
        if response_text:
            payload["response_text"] = response_text
        await self.broadcast(payload)
        print(f"[-> Action SMART_HOME] Cập nhật {len(devices)} thiết bị")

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
