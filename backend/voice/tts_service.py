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
from backend.utils.execution import Deadline, current_deadline, call_sync, setting, remaining, WorkTimeout
import hashlib
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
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


@dataclass(eq=False)
class SpeechSession:
    """All mutable playback resources belong to one utterance."""

    deadline: object = None
    on_finish: Optional[Callable] = None
    on_event: Optional[Callable] = None
    stopped: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    condition: threading.Condition = field(default_factory=threading.Condition)
    slots: threading.Semaphore = field(default_factory=lambda: threading.Semaphore(8))
    results: dict = field(default_factory=dict)
    submitted: int = 0
    closed: bool = False
    failed: bool = False
    process: object = None


class TTSService:
    """Ordered speech with two synthesis workers and bounded prefetch.

    Cancellation cannot abort a gTTS call already inside its SDK. Its result is
    discarded; only the active session may play, emit amplitude or unmute mic.
    """

    def __init__(self, cache_dir: Optional[str] = None):
        self.cache_dir = cache_dir or DEFAULT_CACHE_DIR
        os.makedirs(self.cache_dir, exist_ok=True)
        self.mic = None
        self._lock = threading.RLock()
        self._session = None
        self._amplitude_callback = None
        self.is_enabled = os.getenv("TTS_ENABLED", "true").lower() in ("true", "1", "yes")
        self.player_cmd = self._find_audio_player()
        self._jobs = queue.Queue(maxsize=8)
        self._shutdown = threading.Event()
        self._workers = []
        # Fixed service-wide workers also bound concurrency across interruptions.
        for _ in range(2):
            worker = threading.Thread(target=self._synthesize, daemon=True)
            self._workers.append(worker)
            worker.start()

    def shutdown(self):
        self._shutdown.set()
        self.stop()
        while True:
            try:
                session, _, _ = self._jobs.get_nowait()
                session.slots.release()
                self._jobs.task_done()
            except queue.Empty:
                break
        end = time.monotonic() + 1
        for worker in self._workers:
            worker.join(timeout=max(0, end-time.monotonic()))

    def set_mic(self, mic):
        self.mic = mic

    def set_amplitude_callback(self, callback: Callable[[float], None]):
        self._amplitude_callback = callback

    @property
    def is_speaking(self) -> bool:
        with self._lock:
            return self._session is not None and not self._session.done.is_set()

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

    @staticmethod
    def _callback(callback, *args):
        if callback:
            try:
                callback(*args)
            except Exception as exc:
                print(f"[TTS] Callback failed: {exc}")

    def _emit_amplitude(self, session, value):
        with self._lock:
            if self._session is session and not session.stopped.is_set():
                self._callback(self._amplitude_callback, value)

    def _amplitude_worker(self, session):
        started = time.monotonic()
        while not session.stopped.is_set() and not session.done.is_set():
            elapsed = time.monotonic() - started
            amp = max(0.2, min(0.92, 0.54 + math.sin(elapsed * 28) * 0.28
                               + math.sin(elapsed * 12) * 0.16 + random.uniform(-0.06, 0.06)))
            self._emit_amplitude(session, round(amp, 3))
            session.stopped.wait(0.045)

    def _resume_mic(self, guard):
        if self.mic and hasattr(self.mic, "resume_after_tts"):
            self._callback(self.mic.resume_after_tts, guard)

    def stop(self, session=None):
        """Stop only the requested session; old cleanup cannot stop a new one."""
        with self._lock:
            target = session or self._session
            if target is None or target.done.is_set():
                return
            target.stopped.set()
            with target.condition:
                target.condition.notify_all()
            process = target.process
            if process and process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=0.15)
                except Exception:
                    try:
                        process.kill()
                    except Exception:
                        pass
            target.done.set()
            if self._session is target:
                self._session = None
                self._callback(self._amplitude_callback, 0.0)
                self._resume_mic(0.10)
                self._callback(target.on_event, "cancelled")

    def _synthesize(self):
        while not self._shutdown.is_set():
            try:
                session, index, text = self._jobs.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                if session.stopped.is_set():
                    continue
                try:
                    token = current_deadline.set(session.deadline)
                    try:
                        path = self._cached_audio_file(text) or call_sync(self._generate_audio_file, text,
                            key='tts.synthesis', timeout=setting('TTS_SENTENCE_TIMEOUT', 8), breaker=True)
                    finally:
                        current_deadline.reset(token)
                except Exception as exc:
                    print(f"[TTS] Synthesis failed: {exc}")
                    path = None
                with session.condition:
                    if not session.stopped.is_set() and not session.done.is_set():
                        session.results[index] = path
                        session.condition.notify_all()
            finally:
                self._jobs.task_done()

    def _play(self, session):
        index = 0
        try:
            while not session.stopped.is_set():
                try:
                    session.deadline.remaining()
                except WorkTimeout:
                    session.failed = True
                    break
                with session.condition:
                    session.condition.wait_for(lambda: session.stopped.is_set()
                        or index in session.results
                        or (session.closed and index == session.submitted), timeout=.1)
                    if index not in session.results and not session.stopped.is_set() and not (session.closed and index == session.submitted):
                        continue
                    if session.stopped.is_set() or (session.closed and index == session.submitted):
                        break
                    path = session.results.pop(index)
                session.slots.release()
                index += 1
                if not path or not os.path.exists(path):
                    session.failed = True
                    continue
                process = None
                try:
                    with self._lock:
                        if self._session is not session or session.stopped.is_set():
                            break
                        process = subprocess.Popen(self.player_cmd + [path],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        session.process = process
                    if index == 1: self._callback(session.on_event, 'player_started')
                    if process.wait(timeout=session.deadline.remaining()) != 0 and not session.stopped.is_set():
                        session.failed = True
                except Exception as exc:
                    session.failed = True
                    if process and process.poll() is None:
                        try:
                            process.kill()
                            process.wait(timeout=.2)
                        except Exception:
                            pass
                    print(f"[TTS] Playback failed: {type(exc).__name__}")
                finally:
                    with self._lock:
                        if session.process is process:
                            session.process = None
        finally:
            with self._lock:
                if self._session is session and not session.stopped.is_set():
                    session.done.set()
                    self._session = None
                    self._callback(self._amplitude_callback, 0.0)
                    self._resume_mic(0.25)
                    self._callback(session.on_event, "error" if session.failed else "finished")
                    self._callback(session.on_finish)

    def _cached_audio_file(self, clean_text):
        text_hash = hashlib.md5(clean_text.strip().lower().encode('utf-8')).hexdigest()
        path = os.path.join(self.cache_dir, text_hash + '.mp3')
        try:
            return path if os.path.getsize(path) > 1000 else None
        except OSError:
            return None

    def _generate_audio_file(self, clean_text: str) -> Optional[str]:
        """Tạo file âm thanh MP3 từ text hoặc lấy từ cache"""
        if not clean_text:
            return None
        cached = self._cached_audio_file(clean_text)
        if cached:
            return cached
        if not HAS_GTTS:
            return None

        # Tính toán hash md5 làm tên file cache
        text_hash = hashlib.md5(clean_text.strip().lower().encode("utf-8")).hexdigest()
        cache_path = os.path.join(self.cache_dir, f"{text_hash}.mp3")

        # Nếu đã có trong cache -> Dùng ngay tức thì (0.001s, 100% offline)
        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 1000:
            return cache_path

        fd, temp_path = tempfile.mkstemp(prefix=text_hash + "-", suffix=".tmp", dir=self.cache_dir)
        os.close(fd)
        try:
            tts = gTTS(text=clean_text, lang="vi", slow=False,
                       timeout=(remaining(2), remaining(setting('TTS_SENTENCE_TIMEOUT', 8))))
            tts.save(temp_path)
            remaining()
            os.replace(temp_path, cache_path)
            return cache_path
        except Exception as e:
            print(f"[⚠️ TTS Service] Không thể tạo âm thanh cho câu nói: {e}")
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
            raise

    def start_streaming_speech(self, on_finish: Optional[Callable] = None,
                               on_event: Optional[Callable] = None):
        """Return an explicit session handle for subsequent feed/finish calls."""
        with self._lock:
            if self._shutdown.is_set(): raise RuntimeError("TTS is closed")
            self.stop()
            session = SpeechSession(deadline=Deadline(setting('TTS_SESSION_TIMEOUT', 180), current_deadline.get()),
                                    on_finish=on_finish, on_event=on_event)
            self._session = session
            self._callback(on_event, "started")
            if not self.is_enabled or not self.player_cmd:
                session.done.set()
                session.closed = True
                self._session = None
                self._callback(on_event, "skipped")
                self._callback(on_finish)
                return session
            if self.mic and hasattr(self.mic, "pause_for_tts"):
                self._callback(self.mic.pause_for_tts)
            threading.Thread(target=self._amplitude_worker, args=(session,), daemon=True).start()
            threading.Thread(target=self._play, args=(session,), daemon=True).start()
            return session

    def feed_sentence(self, sentence: str, session=None):
        """Bound pending audio; async callers must feed through asyncio.to_thread."""
        target = session or self._session
        text = clean_text_for_speech(sentence)
        if target is None or not text:
            return False
        while not target.stopped.is_set() and not target.done.is_set():
            try:
                target.deadline.remaining()
            except WorkTimeout:
                return False
            if target.slots.acquire(timeout=0.05):
                break
        else:
            return False
        # Reserve sequence number before synthesis starts, never on completion.
        with target.condition:
            if target.closed or target.stopped.is_set() or target.done.is_set():
                target.slots.release()
                return False
            index = target.submitted
            target.submitted += 1
        while not target.stopped.is_set():
            try:
                self._jobs.put((target, index, text), timeout=0.05)
                return True
            except queue.Full:
                continue
        return False

    def finish_streaming(self, session=None):
        target = session or self._session
        if target is not None:
            with target.condition:
                target.closed = True
                target.condition.notify_all()

    def speak(self, text: str, wait: bool = False, on_finish: Optional[Callable] = None,
              on_event: Optional[Callable] = None):
        session = self.start_streaming_speech(on_finish=on_finish, on_event=on_event)

        def feed():
            try:
                for sentence in split_sentences(clean_text_for_speech(text)):
                    if not self.feed_sentence(sentence, session=session):
                        break
            finally:
                self.finish_streaming(session=session)

        if wait:
            feed()
            session.done.wait()
        elif not session.done.is_set():
            threading.Thread(target=feed, daemon=True).start()
        return session

    async def speak_async(self, text: str):
        """Phương thức bất đồng bộ cho asyncio"""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self.speak, text, True)


# Singleton Instance
_tts_instance: Optional[TTSService] = None
_tts_lock = threading.Lock()

def get_tts_engine() -> TTSService:
    """Trả về Singleton instance của TTSService"""
    global _tts_instance
    with _tts_lock:
        if _tts_instance is None or _tts_instance._shutdown.is_set():
            _tts_instance = TTSService()
        return _tts_instance


if __name__ == "__main__":
    print("=== KIỂM THỬ TTS SERVICE TIẾNG VIỆT ===")
    tts = get_tts_engine()
    sample = "Chào bạn! Tôi là trợ lý AI trên gương thông minh Magic Mirror."
    print(f"[+] Đang phát thử: '{sample}'")
    tts.speak(sample, wait=True)
    print("[+] Kiểm thử hoàn tất thành công!")
