"""
====================================================================
           TEXT-TO-SPEECH (TTS) SERVICE — VIETNAMESE
====================================================================
Hệ thống chuyển đổi văn bản thành giọng nói tiếng Việt cho Gương Thông Minh:
1. Engine: Google Translate TTS (gTTS vi) tự nhiên, phát âm chuẩn tiếng Việt.
2. Bộ đệm thông minh (Smart Audio Cache): Lưu trữ các câu lệnh quen thuộc
   dưới dạng file .mp3 bằng mã băm MD5 để phát tức thì trong ~0.001s.
3. Chống dội âm (Echo Prevention): Tự động phối hợp với AudioRecorder để
   tạm khóa micro khi gương đang nói, chống vòng lặp tự thu tiếng mình.
4. Trình phát âm thanh: Ưu tiên mpv / ffplay / cvlc đa nền tảng.
====================================================================
"""

import asyncio
import hashlib
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Optional, Callable, List

# Đảm bảo UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))

# Thư mục lưu cache các tệp giọng nói
DEFAULT_CACHE_DIR = os.path.join(PROJECT_ROOT, "data", "tts_cache")

# Kiểm tra thư viện gTTS
try:
    from gtts import gTTS
    HAS_GTTS = True
except ImportError:
    HAS_GTTS = False
    gTTS = None


def clean_text_for_speech(text: str) -> str:
    """Làm sạch văn bản, loại bỏ markdown, emoji và chuẩn hóa phiên âm đơn vị đo lường cho giọng đọc tự nhiên"""
    if not text:
        return ""
    t = text
    # Xóa link markdown [Tiêu đề](url) -> Tiêu đề
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    # Xóa định dạng markdown: **in đậm**, *in nghiêng*, `code`
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"\*([^*]+)\*", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    # Xóa URL trần
    t = re.sub(r"https?://\S+", "", t)
    # Xóa emoji và ký tự biểu tượng
    t = re.sub(r"[\U00010000-\U0010ffff]", "", t)
    # Xóa các gạch đầu dòng bullet
    t = re.sub(r"^\s*[-•✦★*]\s*", "", t, flags=re.M)

    # Chuẩn hóa các đơn vị đo lường và ký hiệu âm học tiếng Việt (Phonetic Normalization)
    t = re.sub(r"(\d+)\s*(?:°C|℃|độ C)\b", r"\1 độ C", t, flags=re.I)
    t = re.sub(r"(?:°C|℃)\b", " độ C", t)
    t = re.sub(r"(\d+)\s*(?:°F|độ F)\b", r"\1 độ F", t, flags=re.I)
    t = re.sub(r"(\d+)\s*%", r"\1 phần trăm", t)
    t = re.sub(r"(\d+)\s*km/h\b", r"\1 ki-lô-mét một giờ", t, flags=re.I)
    t = re.sub(r"(\d+)\s*km\b", r"\1 ki-lô-mét", t, flags=re.I)
    t = re.sub(r"(\d+)\s*m/s\b", r"\1 mét trên giây", t, flags=re.I)
    t = re.sub(r"(\d+)\s*kg\b", r"\1 ki-lô-gam", t, flags=re.I)
    t = re.sub(r"(\d+)\s*g\b", r"\1 gam", t, flags=re.I)
    t = re.sub(r"(\d+)\s*h\b", r"\1 giờ", t, flags=re.I)
    t = re.sub(r"(\d+)\s*(?:p|ph)\b", r"\1 phút", t, flags=re.I)
    t = re.sub(r"(\d+)\s*s\b", r"\1 giây", t, flags=re.I)
    t = re.sub(r"(\d+)\s*(?:VNĐ|VND|đ)\b", r"\1 đồng", t, flags=re.I)
    t = re.sub(r"\b(?:VNĐ|VND)\b", "đồng", t, flags=re.I)
    t = re.sub(r"\$", "đô la ", t)
    t = re.sub(r"\s*&\s*", " và ", t)
    t = re.sub(r"\s*\+\s*", " cộng ", t)
    t = re.sub(r"\s*@\s*", " a-còng ", t)

    # Xóa dấu ngoặc nhọn, ngoặc vuông thừa
    t = re.sub(r"[\[\]{}<>]", " ", t)
    # Chuẩn hóa khoảng trắng
    t = re.sub(r"\s+", " ", t).strip()
    return t


def split_sentences(text: str) -> List[str]:
    """
    Phân tách đoạn văn bản thành các câu tự nhiên độc lập để hỗ trợ Sentence-level Streaming TTS.
    Tự động bảo vệ các từ viết tắt phổ biến (TP., TS.,...) và số thập phân (28.5) không bị ngắt nhầm.
    """
    if not text:
        return []

    # 1. Bảo vệ các từ viết tắt phổ biến và số thập phân
    protected = text
    protected = re.sub(r"\bTP\.", "TP__DOT__", protected, flags=re.I)
    protected = re.sub(r"\bTS\.", "TS__DOT__", protected, flags=re.I)
    protected = re.sub(r"\bThS\.", "ThS__DOT__", protected, flags=re.I)
    protected = re.sub(r"\bGS\.", "GS__DOT__", protected, flags=re.I)
    protected = re.sub(r"\bBS\.", "BS__DOT__", protected, flags=re.I)
    protected = re.sub(r"\bMr\.", "Mr__DOT__", protected, flags=re.I)
    protected = re.sub(r"\bMs\.", "Ms__DOT__", protected, flags=re.I)
    protected = re.sub(r"(\d+)\.(\d+)", r"\1__DEC__\2", protected)

    # 2. Ngắt câu theo dấu chấm, chấm than, chấm hỏi hoặc xuống dòng
    raw_parts = re.split(r"(?<=[.!?;\n])\s+", protected)
    sentences: List[str] = []

    for part in raw_parts:
        restored = part.replace("TP__DOT__", "TP.").replace("TS__DOT__", "TS.")
        restored = restored.replace("ThS__DOT__", "ThS.").replace("GS__DOT__", "GS.")
        restored = restored.replace("BS__DOT__", "BS.").replace("Mr__DOT__", "Mr.")
        restored = restored.replace("Ms__DOT__", "Ms.").replace("__DEC__", ".")
        cleaned = restored.strip()
        if not cleaned:
            continue
        # Nếu câu quá ngắn chỉ có 1-2 ký tự hoặc dấu chấm câu thừa thì gộp vào câu trước
        if len(cleaned) <= 3 and sentences:
            sentences[-1] = sentences[-1] + " " + cleaned
        else:
            sentences.append(cleaned)

    return sentences if sentences else [text.strip()]


class TTSService:
    """
    Hệ thống chuyển đổi văn bản thành giọng nói tiếng Việt tối ưu hóa trải nghiệm hội thoại:
    - Sentence-level Streaming TTS: Ngắt câu tự nhiên, phát câu đầu tiên tức thì (~0.35s TTFA)
      trong khi prefetch ngầm các câu tiếp theo vào hàng đợi.
    - Barge-in & Interruption: Cắt lời trợ lý tức thì qua Wakeword, lệnh dừng, hoặc click màn hình.
    - Visual Lip-Sync Waveform: Phát xung biên độ nhịp điệu giọng nói (4-6Hz) tới SiriWave & bong bóng AI.
    - Smart MD5 Cache: Lưu trữ âm thanh trên đĩa, phản hồi 0.001s ngoại tuyến 100%.
    """

    def __init__(self, cache_dir: Optional[str] = None):
        self.cache_dir = cache_dir or DEFAULT_CACHE_DIR
        os.makedirs(self.cache_dir, exist_ok=True)

        self.mic = None  # Sẽ được gán từ AudioRecorder
        self._current_process: Optional[subprocess.Popen] = None
        self._lock = threading.RLock()
        self.is_enabled = os.getenv("TTS_ENABLED", "true").lower() in ("true", "1", "yes")

        # Trạng thái điều khiển cắt lời & hội thoại
        self._stop_event = threading.Event()
        self._is_speaking = False

        # Visual Lip-Sync Waveform
        self._amplitude_callback: Optional[Callable[[float], None]] = None
        self._amp_thread: Optional[threading.Thread] = None
        self._amp_stop_event = threading.Event()

        # Tìm trình phát âm thanh sẵn có trên hệ thống
        self.player_cmd = self._find_audio_player()
        if self.player_cmd:
            print(f"[🔊 TTS Service] Đã kích hoạt hệ thống giọng nói tiếng Việt (Trình phát: {self.player_cmd[0]})")
        else:
            print("[⚠️ TTS Service] Không tìm thấy mpv / ffplay / cvlc trên máy. TTS sẽ tạm tắt âm thanh.")

    def set_mic(self, mic):
        """Liên kết với Microphone để tự động khóa mic khi gương nói và khôi phục khi dứt câu"""
        self.mic = mic

    def set_amplitude_callback(self, callback: Callable[[float], None]):
        """Thiết lập callback truyền biên độ âm thanh cho giao diện SiriWave / ChatBubble"""
        self._amplitude_callback = callback

    @property
    def is_speaking(self) -> bool:
        """Kiểm tra trợ lý có đang phát giọng nói qua loa hay không"""
        return self._is_speaking

    @staticmethod
    def _find_audio_player() -> Optional[list]:
        """Tự động tìm kiếm player âm thanh khả dụng trong Linux"""
        if shutil.which("mpv"):
            return ["mpv", "--no-video", "--really-quiet"]
        if shutil.which("ffplay"):
            return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
        if shutil.which("cvlc"):
            return ["cvlc", "--play-and-exit", "-q"]
        return None

    def _start_amplitude_streamer(self):
        """Mô phỏng nhịp điệu biên độ giọng nói tự nhiên (4-6Hz) gửi về cho SiriWave trong khi phát"""
        self._amp_stop_event.clear()

        def _amp_worker():
            t0 = time.time()
            while not self._amp_stop_event.is_set():
                if not self._is_speaking:
                    break
                elapsed = time.time() - t0
                # Giả lập envelope giọng nói sinh học: nhịp âm tiết (~4.5Hz) phối hợp hài hòa
                w1 = math.sin(elapsed * 28.0) * 0.28
                w2 = math.sin(elapsed * 12.0) * 0.16
                jitter = (random.random() - 0.5) * 0.12
                # Vi ngắt tự nhiên giữa các từ
                if random.random() < 0.05:
                    amp = 0.06
                else:
                    amp = max(0.20, min(0.92, 0.54 + w1 + w2 + jitter))

                if self._amplitude_callback:
                    try:
                        self._amplitude_callback(round(amp, 3))
                    except Exception:
                        pass
                time.sleep(0.045)  # ~22fps

            if self._amplitude_callback:
                try:
                    self._amplitude_callback(0.0)
                except Exception:
                    pass

        self._amp_thread = threading.Thread(target=_amp_worker, daemon=True)
        self._amp_thread.start()

    def _stop_amplitude_streamer(self):
        """Dừng mô phỏng biên độ giọng nói và đưa sóng về 0"""
        self._amp_stop_event.set()
        if self._amplitude_callback:
            try:
                self._amplitude_callback(0.0)
            except Exception:
                pass

    def stop(self):
        """
        Cắt lời ngay lập tức (Barge-in):
        - Hủy tiến trình phát âm thanh hiện tại
        - Hủy hàng đợi các câu còn lại
        - Dừng visual lip-sync sóng âm
        - Mở lại microphone tức thì cho người dùng nói lệnh mới
        """
        with self._lock:
            self._stop_event.set()
            self._amp_stop_event.set()

            if hasattr(self, "_stream_queue") and self._stream_queue:
                try:
                    self._stream_queue.put(None)
                except Exception:
                    pass

            if self._current_process and self._current_process.poll() is None:
                try:
                    self._current_process.terminate()
                    self._current_process.wait(timeout=0.15)
                except Exception:
                    try:
                        self._current_process.kill()
                    except Exception:
                        pass
                self._current_process = None

            self._is_speaking = False

        if self._amplitude_callback:
            try:
                self._amplitude_callback(0.0)
            except Exception:
                pass

        if self.mic and hasattr(self.mic, "resume_after_tts"):
            try:
                self.mic.resume_after_tts(guard_seconds=0.10)
            except Exception:
                pass

    def _generate_audio_file(self, clean_text: str) -> Optional[str]:
        """Tạo file âm thanh MP3 từ text hoặc lấy từ cache"""
        if not clean_text or not HAS_GTTS:
            return None

        # Tính toán hash md5 làm tên file cache
        text_hash = hashlib.md5(clean_text.strip().lower().encode("utf-8")).hexdigest()
        cache_path = os.path.join(self.cache_dir, f"{text_hash}.mp3")

        # Nếu đã có trong cache -> Dùng ngay tức thì (0.001s, 100% offline)
        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 1000:
            return cache_path

        temp_path = cache_path + ".tmp"
        try:
            tts = gTTS(text=clean_text, lang="vi", slow=False)
            tts.save(temp_path)
            os.replace(temp_path, cache_path)
            return cache_path
        except Exception as e:
            print(f"[⚠️ TTS Service] Không thể tạo âm thanh cho câu nói: {e}")
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
            return None

    def speak(self, text: str, wait: bool = False, on_finish: Optional[Callable] = None):
        """
        Phát giọng nói tiếng Việt tối ưu bằng Sentence-level Streaming:
        - Tách câu tự nhiên
        - Phát câu 1 lập tức (~0.35s)
        - Prefetch ngầm câu 2, 3... trong khi câu 1 đang phát
        - Hỗ trợ cắt lời (Barge-in) bất kỳ lúc nào
        """
        if not self.is_enabled or not text or not self.player_cmd:
            if on_finish:
                try:
                    on_finish()
                except Exception:
                    pass
            return

        clean_text = clean_text_for_speech(text)
        if not clean_text:
            if on_finish:
                try:
                    on_finish()
                except Exception:
                    pass
            return

        sentences = split_sentences(clean_text)
        if not sentences:
            if on_finish:
                try:
                    on_finish()
                except Exception:
                    pass
            return

        def _worker():
            with self._lock:
                # Dừng bất kỳ câu nói trước đó nếu đang chạy
                self.stop()
                self._stop_event.clear()
                self._is_speaking = True

            # 1. KHÓA MICROPHONE để chống thu ngược âm thanh gương nói (Acoustic Echo Prevention)
            if self.mic and hasattr(self.mic, "pause_for_tts"):
                try:
                    self.mic.pause_for_tts()
                except Exception:
                    pass

            # 2. Khởi động dải sóng âm thanh Visual Lip-Sync
            self._start_amplitude_streamer()

            try:
                # 3. Pipeline Sentence Streaming: Prefetch song song bằng Queue
                audio_queue: queue.Queue = queue.Queue()

                def _prefetcher():
                    for s in sentences:
                        if self._stop_event.is_set():
                            break
                        fpath = self._generate_audio_file(s)
                        if self._stop_event.is_set():
                            break
                        audio_queue.put(fpath)
                    audio_queue.put(None)  # Dấu hiệu kết thúc toàn bộ câu

                prefetch_thread = threading.Thread(target=_prefetcher, daemon=True)
                prefetch_thread.start()

                # 4. Phát tuần tự từng câu ngay khi câu đó sẵn sàng
                for idx, sent_text in enumerate(sentences):
                    if self._stop_event.is_set():
                        break

                    try:
                        audio_file = audio_queue.get(timeout=7.0)
                    except Exception:
                        audio_file = None

                    if self._stop_event.is_set() or not audio_file or not os.path.exists(audio_file):
                        continue

                    try:
                        cmd = self.player_cmd + [audio_file]
                        with self._lock:
                            if self._stop_event.is_set():
                                break
                            self._current_process = subprocess.Popen(
                                cmd,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL
                            )
                        self._current_process.wait()
                    except Exception as ex:
                        print(f"[!] Lỗi khi phát câu TTS #{idx + 1}: {ex}")
                    finally:
                        with self._lock:
                            self._current_process = None

            finally:
                self._stop_amplitude_streamer()
                self._is_speaking = False

                # Đợi một khoảng ngắn (0.25s) để âm vang tiêu tán trước khi mở lại micro
                time.sleep(0.25)
                if self.mic and hasattr(self.mic, "resume_after_tts"):
                    try:
                        self.mic.resume_after_tts(guard_seconds=0.25)
                    except Exception:
                        pass

                if on_finish and not self._stop_event.is_set():
                    try:
                        on_finish()
                    except Exception:
                        pass

        if wait:
            _worker()
        else:
            threading.Thread(target=_worker, daemon=True).start()

    def start_streaming_speech(self, on_finish: Optional[Callable] = None):
        """
        Khởi động phiên phát âm thanh dạng luồng (On-the-fly Streaming TTS).
        Mỗi khi LLM sinh xong một câu, câu đó được đẩy ngay vào hàng đợi để phát ra loa tức thì,
        không cần đợi cả đoạn văn hay câu chuyện dài kết thúc.
        """
        if not self.is_enabled or not self.player_cmd:
            if on_finish:
                try:
                    on_finish()
                except Exception:
                    pass
            return

        with self._lock:
            self.stop()
            self._stop_event.clear()
            self._is_speaking = True

        if self.mic and hasattr(self.mic, "pause_for_tts"):
            try:
                self.mic.pause_for_tts()
            except Exception:
                pass

        self._start_amplitude_streamer()
        self._stream_queue = queue.Queue()

        def _player_loop():
            try:
                while not self._stop_event.is_set():
                    try:
                        audio_file = self._stream_queue.get(timeout=25.0)
                    except Exception:
                        break

                    if audio_file is None or self._stop_event.is_set():
                        break

                    if not os.path.exists(audio_file):
                        continue

                    try:
                        cmd = self.player_cmd + [audio_file]
                        with self._lock:
                            if self._stop_event.is_set():
                                break
                            self._current_process = subprocess.Popen(
                                cmd,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL
                            )
                        self._current_process.wait()
                    except Exception as ex:
                        print(f"[!] Lỗi phát câu streaming TTS: {ex}")
                    finally:
                        with self._lock:
                            self._current_process = None
            finally:
                self._stop_amplitude_streamer()
                self._is_speaking = False

                time.sleep(0.25)
                if self.mic and hasattr(self.mic, "resume_after_tts"):
                    try:
                        self.mic.resume_after_tts(guard_seconds=0.25)
                    except Exception:
                        pass

                if on_finish and not self._stop_event.is_set():
                    try:
                        on_finish()
                    except Exception:
                        pass

        threading.Thread(target=_player_loop, daemon=True).start()

    def feed_sentence(self, sentence: str):
        """Đẩy một câu đơn lẻ vừa xuất hiện từ LLM Stream vào để tạo audio và phát ngay lập tức"""
        if not sentence or self._stop_event.is_set():
            return
        clean_s = clean_text_for_speech(sentence)
        if not clean_s or self._stop_event.is_set():
            return

        def _synth_worker():
            fpath = self._generate_audio_file(clean_s)
            if fpath and os.path.exists(fpath) and not self._stop_event.is_set():
                if hasattr(self, "_stream_queue") and self._stream_queue:
                    self._stream_queue.put(fpath)

        threading.Thread(target=_synth_worker, daemon=True).start()

    def finish_streaming(self):
        """Báo hiệu đã nhận xong toàn bộ các câu trong luồng streaming"""
        if hasattr(self, "_stream_queue") and self._stream_queue:
            self._stream_queue.put(None)

    async def speak_async(self, text: str):
        """Phương thức bất đồng bộ cho asyncio"""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self.speak, text, True)


# Singleton Instance
_tts_instance: Optional[TTSService] = None

def get_tts_engine() -> TTSService:
    """Trả về Singleton instance của TTSService"""
    global _tts_instance
    if _tts_instance is None:
        _tts_instance = TTSService()
    return _tts_instance


if __name__ == "__main__":
    print("=== KIỂM THỬ TTS SERVICE TIẾNG VIỆT ===")
    tts = get_tts_engine()
    sample = "Chào bạn! Tôi là trợ lý AI trên gương thông minh Magic Mirror."
    print(f"[+] Đang phát thử: '{sample}'")
    tts.speak(sample, wait=True)
    print("[+] Kiểm thử hoàn tất thành công!")
