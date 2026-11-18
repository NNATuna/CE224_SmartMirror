"""Microphone lifecycle and wakeword events.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import time

from backend.voice.audio_recorder import RealMicrophone


class MicrophoneControllerMixin:
    """Microphone lifecycle and wakeword events."""

    def start_real_mic(self, sensitivity: float = 12.0, enable_stt: bool = True, enable_wakeword: bool = True, enable_live_display: bool = True) -> bool:
        """Kích hoạt microphone thật: Rung sóng Siri theo âm lượng, Nhận diện 'Hey Mirror' (Wakeword) & STT tiếng Việt"""
        self._mic_options = dict(sensitivity=sensitivity, enable_stt=enable_stt,
                                 enable_wakeword=enable_wakeword, enable_live_display=enable_live_display)
        if getattr(self, '_closing', False): return False
        if not RealMicrophone:
            print("[!] RealMicrophone chưa sẵn sàng. Hãy cài: python -m pip install sounddevice numpy onnxruntime")
            return False

        if self.mic and self.mic.is_running:
            return True

        def _on_amp(val: float):
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self.send_amplitude(val), self._loop)

        def _on_speech(text: str, latency: float = 0.0):
            if self._loop and self._loop.is_running():
                # Tự động đưa câu nói của người dùng vào Gemini NLU Router!
                started = getattr(self, '_voice_trace_started', None)
                endpoint = getattr(self, '_voice_trace_endpoint', None)
                self._voice_trace_endpoint = None
                self._voice_trace_started = None
                fut = asyncio.run_coroutine_threadsafe(self.handle_user_prompt(text, stt_latency=latency,
                                                       voice_started=started, voice_endpoint=endpoint), self._loop)
                fut.add_done_callback(lambda f: not f.cancelled() and f.exception() and print(f"[❌ Lỗi NLU Router]: {f.exception()}"))

        def _on_wakeword(score: float):
            if self._loop and self._loop.is_running():
                fut = asyncio.run_coroutine_threadsafe(self.handle_wakeword_triggered(score), self._loop)
                fut.add_done_callback(lambda f: not f.cancelled() and f.exception() and print(f"[❌ Lỗi Wakeword Event]: {f.exception()}"))

        def _on_endpoint(timestamp):
            self._voice_trace_endpoint = timestamp

        self.mic = RealMicrophone(
            on_endpoint_callback=_on_endpoint,
            on_amplitude_callback=_on_amp,
            on_speech_detected_callback=_on_speech,
            on_wakeword_detected_callback=_on_wakeword,
            sensitivity=sensitivity,
            enable_stt=enable_stt,
            enable_wakeword=enable_wakeword,
            enable_live_display=enable_live_display
        )
        if self.tts:
            self.tts.set_mic(self.mic)
            # TTS keeps its speech-scoped bridge; microphone amplitude is independent.
        started = self.mic.start()
        if getattr(self, '_closing', False):
            self.stop_real_mic()
            return False
        return started

    async def handle_wakeword_triggered(self, score: float = 1.0):
        """
        Xử lý sự kiện khi phát hiện từ khóa đánh thức 'Hey Mirror' (Wakeword Engine):
        1. Gửi sự kiện WAKEWORD_TRIGGERED để UI MagicMirror lập tức PAUSE bài hát đang phát
        2. Nếu trợ lý đang nói -> Lập tức cắt lời (Barge-in qua Wakeword)
        3. Nếu gương đang ở State 0 (Ngủ / Tắt màn hình):
           - Đánh thức gương sang State 1 (Active)
           - Bật màn hình phần cứng (HDMI / Wayland)
           - Phát chuông báo (Chime) và đưa trợ lý vào trạng thái sẵn sàng lắng nghe
        4. Nếu gương đã ở State 1 (Đang thức):
           - Phát chuông báo (Chime)
           - Kích hoạt trạng thái 'Đang lắng nghe...'
        """
        print(f"\n[🔥 WAKEWORD EVENT] Nhận diện thành công 'Hey Mirror'! (Khớp: {score*100:.1f}%)")

        self._voice_trace_started = time.monotonic()
        self._voice_trace_endpoint = None
        # Wakeword cancels thinking/stream generation as well as playback.
        self._cancel_current_request()
        self.current_sub_state = "idle"
        await self.send_amplitude(0.0)

        # Lập tức thông báo cho MagicMirror tạm dừng nhạc ngay mili-giây đầu tiên
        await self.broadcast({
            "action": "WAKEWORD_TRIGGERED",
            "score": float(score),
            "pause_music": True
        })

        if self.current_state == 0:
            print("[🖥️ Display] Màn hình đang tắt (State 0) -> Đang bật màn hình và thức giấc (State 1)...")
            await self.set_state(1, text="Gương đã hoạt động", sub_state="idle")
            await self.ai_listen("Chào bạn, tôi đang lắng nghe...", timeout_sec=10, preserve_audio=True)
        else:
            await self.ai_listen("Tôi đang lắng nghe...", timeout_sec=10, preserve_audio=True)

    def stop_real_mic(self):
        """Dừng thu âm từ micro"""
        if self.mic:
            self.mic.stop()
            self.mic = None
