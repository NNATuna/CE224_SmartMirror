"""Smart Mirror application runner. Timings and readiness require runtime evidence."""

import argparse
import asyncio
import os
import signal
import sys
import time
from typing import Optional, Tuple

# Đảm bảo UTF-8 trên terminal
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from backend.config import load_environment

from backend.mirror_server import MirrorBackend
from backend.voice.pulse_capture import input_sources
from backend.voice.stt_service import get_stt_engine, HybridSTT
from backend.voice.wakeword import get_wakeword_detector, WakeWordDetector


def detect_hardware(cam_index: int = 0, mic_index: Optional[int] = None) -> Tuple[str, str, bool]:
    """Phát hiện chi tiết thông tin phần cứng Microphone và Camera thực tế"""
    mic_name = "Microphone mặc định hệ thống"
    preference = os.getenv("MIC_PREFERRED_SOURCE", "").strip()
    sources = input_sources(preference) if preference and mic_index is None else None
    if sources:
        source = sources[0]
        mic_name = f"{source.description} ({'ưu tiên' if source.preferred else 'dự phòng'})"
    else:
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            in_idx = mic_index
            if in_idx is None:
                in_idx = next((idx for idx, dev in enumerate(devices)
                               if dev.get('max_input_channels', 0) > 0 and any(
                                   key in dev.get('name', '').lower() for key in ('usb', 'composite', 'webcam', 'camera')
                               )), sd.default.device[0])
            if in_idx is not None and 0 <= in_idx < len(devices):
                d = devices[in_idx]
                mic_name = f"#{in_idx} {d['name']} ({d['max_input_channels']} in)"
        except Exception:
            mic_name = f"Microphone (index {mic_index or 0})"

    cam_info = f"Camera index {cam_index} (Chưa mở)"
    cam_ready = False
    try:
        import cv2
        if os.name != "nt":
            cap = cv2.VideoCapture(cam_index, cv2.CAP_V4L2)
        else:
            cap = cv2.VideoCapture(cam_index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(cam_index)

        if cap.isOpened():
            from backend.hardware.camera_service import configure_capture
            configure_capture(cap)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cam_info = f"#{cam_index} OpenCV Camera ({w}x{h})"
            cam_ready = True
            cap.release()
        else:
            cam_info = f"#{cam_index} Không mở được camera"
    except Exception as e:
        cam_info = f"#{cam_index} Lỗi: {e}"

    return mic_name, cam_info, cam_ready


def get_stt_description(stt_engine: Optional[HybridSTT]) -> str:
    """Xác định thông tin chuỗi STT đang hoạt động"""
    if not stt_engine or not stt_engine.is_ready:
        return "🔴 Chưa tải được mô hình STT"

    sources = ', '.join(stt_engine.configured_sources())
    return f"Đã cấu hình: {sources} (cloud chưa được thăm dò)"


def print_banner(
    host: str,
    port: int,
    backend: MirrorBackend,
    stt_engine: Optional[HybridSTT],
    wake_ready: bool,
    mic_name: str,
    cam_info: str,
    cam_ready: bool,
    gain: float,
    wake_thresh: float,
    vad_thresh: float
):
    """In giao diện dashboard tổng quan hệ thống khi khởi động"""
    ai_status = "🟡 Đã cấu hình API (chưa thăm dò mạng)" if (backend.ai and backend.ai.is_api_active()) else "🟡 Fallback Regex Cục bộ"
    cam_status = f"🟢 {cam_info}" if cam_ready else f"🟡 {cam_info}"
    wake_status = f"🟢 Sẵn sàng (openWakeWord 'Hey Mirror' | Ngưỡng {wake_thresh*100:.0f}%)" if wake_ready else "🔴 Chưa tải được mô hình Wakeword"
    stt_status = get_stt_description(stt_engine)
    disp_status = "🟡 Adapter DPMS (chưa xác nhận màn hình)" if backend.display else "🟡 Mặc định"

    mic_full_info = f"{mic_name} | Gain: {gain:.1f}x | VAD: {vad_thresh:.3f}"

    print(f"""
╔══════════════════════════════════════════════════════════════════════════════╗
║               🔮 SMART MIRROR 2.0 — APPLIANCE BACKEND SERVER                 ║
╠══════════════════════════════════════════════════════════════════════════════╣
║ • WebSocket Server : ws://{host}:{port:<5}                                          ║
║ • Microphone tìm thấy: {mic_full_info:<55}║
║ • Camera Hardware  : {cam_status:<55}║
║ • Wakeword Engine  : {wake_status:<55}║
║ • Speech-to-Text   : {stt_status:<55}║
║ • NLU Router (AI)  : {ai_status:<55}║
║ • Màn hình Gương   : {disp_status:<55}║
╠══════════════════════════════════════════════════════════════════════════════╣
║ [🎙️ Hands-Free Mic] Hô 'Hey Mirror' rồi nói câu lệnh tiếng Việt tự nhiên.     ║
║ [⌨️ Console Input] Bạn cũng có thể gõ câu lệnh vào đây rồi nhấn Enter.        ║
║ [⌨️ Phím tắt nhanh] '0': Ngủ | '1': Thức | 'p': Chụp ảnh | 'c': Quét camera   ║
║                    'm': Bật nhạc | 'w': Xem ảnh | 'wake': Hey Mirror | 'q': Thoát ║
╚══════════════════════════════════════════════════════════════════════════════╝
""")


async def console_input_loop(backend: MirrorBackend, stop_event: asyncio.Event):
    """Vòng lặp nhận lệnh từ bàn phím console (khi chạy có terminal TTY)"""
    if not sys.stdin.isatty():
        return

    loop = asyncio.get_running_loop()
    lines = asyncio.Queue(maxsize=16)
    def readable():
        line = sys.stdin.readline()
        if not line:
            loop.remove_reader(sys.stdin.fileno())
            return
        if not lines.full(): lines.put_nowait(line.strip())
    try:
        loop.add_reader(sys.stdin.fileno(), readable)
    except (NotImplementedError, PermissionError):
        return
    try:
        while not stop_event.is_set():
            cmd = await lines.get()
            if stop_event.is_set():
                break
            if not cmd:
                continue

            cmd_lower = cmd.lower()

            if cmd_lower in ["q", "quit", "exit"]:
                print("\n[🛑 Người dùng yêu cầu dừng] Đang đóng ứng dụng...")
                stop_event.set()
                break
            elif cmd_lower == "0":
                print(">>> [Phím tắt] Chuyển gương sang State 0 (Ngủ / Màn hình tắt đen)...")
                await backend.set_sleep()
            elif cmd_lower == "1":
                print(">>> [Phím tắt] Chuyển gương sang State 1 (Thức / Màn hình bật sáng)...")
                await backend.set_active()
            elif cmd_lower in ["wake", "hey mirror", "k"]:
                print(">>> [Phím tắt] Giả lập sự kiện đánh thức 'Hey Mirror'...")
                await backend.handle_wakeword_triggered(score=1.0)
            elif cmd_lower == "p":
                if backend.photo_mode_active:
                    print(">>> [Phím tắt] Bắt đầu đếm ngược 3s chụp ảnh webcam...")
                    await backend.start_photo_countdown(countdown=3)
                else:
                    print(">>> [Phím tắt] Mở camera soi gương tạo dáng...")
                    await backend.open_photo_preview()
            elif cmd_lower in ["x", "cancel", "huy"]:
                print(">>> [Phím tắt] Hủy chụp ảnh / đóng camera preview...")
                await backend.cancel_photo_mode()
            elif cmd_lower == "c":
                print(">>> [Phím tắt] Chụp webcam và quét phân tích thị giác (Vision AI)...")
                await backend.search_camera_vision()
            elif cmd_lower == "m":
                print(">>> [Phím tắt] Thử phát bài hát mẫu...")
                await backend.handle_user_prompt("Bật bài Nơi này có anh")
            elif cmd_lower == "w":
                print(">>> [Phím tắt] Thử tìm ảnh con mèo...")
                await backend.handle_user_prompt("Cho tôi xem ảnh con mèo")
            elif cmd_lower == "h":
                print(">>> [Phím tắt] Thử bật đèn phòng khách...")
                await backend.handle_user_prompt("Bật đèn phòng khách")
            elif cmd_lower == "stt":
                stt_engine = get_stt_engine()
                desc = get_stt_description(stt_engine)
                print(f">>> [Trạng thái STT] {desc}")
            else:
                # Gõ câu tự nhiên -> chuyển vào pipeline Gemini NLU Router
                await backend.handle_user_prompt(cmd)
    finally:
        loop.remove_reader(sys.stdin.fileno())


async def run_app(args):
    """Vòng lặp chính quản lý vòng đời ứng dụng Smart Mirror"""
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    # Thiết lập biến môi trường phần cứng & âm thanh
    if args.cam_index is not None:
        os.environ["CAMERA_INDEX"] = str(args.cam_index)
    if args.mic_index is not None:
        os.environ["MIC_DEVICE_INDEX"] = str(args.mic_index)
    if args.gain is not None:
        os.environ["MIC_SOFTWARE_GAIN"] = str(args.gain)
    if args.threshold is not None:
        os.environ["WAKEWORD_THRESHOLD"] = str(args.threshold)
    if args.vad_thresh is not None:
        os.environ["VAD_VOICE_THRESHOLD"] = str(args.vad_thresh)
    if args.provider is not None:
        os.environ["STT_PROVIDER"] = str(args.provider)

    active_gain = float(os.getenv("MIC_SOFTWARE_GAIN", "3.2"))
    active_wake_thresh = float(os.getenv("WAKEWORD_THRESHOLD", "0.55"))
    active_vad_thresh = float(os.getenv("VAD_VOICE_THRESHOLD", "0.055"))

    # 1. Khởi tạo Backend Server (WebSocket 8085)
    backend = MirrorBackend(host=args.host, port=args.port)
    input_task = None
    startup_complete = False
    owner = asyncio.current_task()
    def request_stop():
        stop_event.set()
        if not startup_complete: owner.cancel()
    installed_signals = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, request_stop)
        except NotImplementedError:
            pass
        else:
            installed_signals.append(sig)
    try:
        await backend.start_server()
        from backend.utils.execution import run_blocking
        mic_name, cam_info, cam_ready = await run_blocking(
            detect_hardware, cam_index=args.cam_index, mic_index=args.mic_index, key='hardware.probe', timeout=8)
        stt_engine = await run_blocking(get_stt_engine, provider=args.provider, key='stt.init', timeout=30)
        backend.stt_engine = stt_engine
        wakeword_engine = await run_blocking(get_wakeword_detector, key='wake.init', timeout=30)
        wake_ready = bool(wakeword_engine and wakeword_engine.is_ready)
        if wakeword_engine: wakeword_engine.threshold = active_wake_thresh
        print_banner(args.host, args.port, backend, stt_engine, wake_ready, mic_name, cam_info,
                     cam_ready, active_gain, active_wake_thresh, active_vad_thresh)
        await backend.set_state(int(args.initial_state), text='Hệ thống đã khởi động', sub_state='idle')
        await run_blocking(backend.start_real_mic, sensitivity=args.sensitivity, enable_stt=args.enable_stt,
                           enable_wakeword=args.enable_wakeword, enable_live_display=args.enable_live_display,
                           key='mic.lifecycle', timeout=8)
        backend.start_background_services()
        input_task = asyncio.create_task(console_input_loop(backend, stop_event))
        startup_complete = True
        await stop_event.wait()
    except asyncio.CancelledError:
        if not stop_event.is_set(): raise
    finally:
        if input_task:
            input_task.cancel()
            await asyncio.gather(input_task, return_exceptions=True)
        await backend.shutdown()
        for sig in installed_signals:
            loop.remove_signal_handler(sig)


def main():
    default_gain = float(os.getenv("MIC_SOFTWARE_GAIN", "3.2"))
    default_wake = float(os.getenv("WAKEWORD_THRESHOLD", "0.55"))
    default_vad = float(os.getenv("VAD_VOICE_THRESHOLD", "0.055"))
    default_provider = os.getenv("STT_PROVIDER", "auto")

    parser = argparse.ArgumentParser(description="Smart Mirror 2.0 Backend Master Appliance Runner")
    parser.add_argument("--host", default=os.getenv("BACKEND_HOST", "127.0.0.1"), help="WebSocket Host (mặc định 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.getenv("BACKEND_PORT", "8085")), help="WebSocket Port (mặc định 8085)")
    parser.add_argument("--cam-index", type=int, default=int(os.getenv("CAMERA_INDEX", "0")), help="Camera device index (mặc định 0)")
    parser.add_argument("--mic-index", type=int, default=int(os.getenv("MIC_DEVICE_INDEX")) if os.getenv("MIC_DEVICE_INDEX") else None, help="Microphone device index (mặc định None - tự động chọn)")
    parser.add_argument("--gain", type=float, default=default_gain, help=f"Hệ số tiền khuếch đại mic (mặc định {default_gain:.1f}x)")
    parser.add_argument("--threshold", type=float, default=default_wake, help=f"Ngưỡng kích hoạt 'Hey Mirror' (mặc định {default_wake:.2f})")
    parser.add_argument("--vad-thresh", type=float, default=default_vad, help=f"Ngưỡng nhạy VAD (mặc định {default_vad:.3f})")
    parser.add_argument("--provider", type=str, default=default_provider, choices=["auto", "google", "groq", "gemini", "local"],
                        help="Bộ giải mã STT: auto (khuyên dùng), google, groq, gemini, local (Zipformer-30M)")
    parser.add_argument("--sensitivity", type=float, default=float(os.getenv("MIC_SENSITIVITY", "12.0")), help="Độ nhạy biên độ sóng Siri (mặc định 12.0)")
    parser.add_argument("--initial-state", type=int, default=int(os.getenv("INITIAL_STATE", "1")), help="Trạng thái ban đầu: 1 (Active) hoặc 0 (Sleep)")
    parser.add_argument("--enable-wakeword", action="store_true", default=True, help="Bật nhận diện từ khóa 'Hey Mirror'")
    parser.add_argument("--no-wakeword", dest="enable_wakeword", action="store_false", help="Tắt nhận diện từ khóa 'Hey Mirror'")
    parser.add_argument("--enable-stt", action="store_true", default=True, help="Bật nhận dạng giọng nói STT")
    parser.add_argument("--no-stt", dest="enable_stt", action="store_false", help="Tắt nhận dạng giọng nói STT")
    parser.add_argument("--no-live-bar", dest="enable_live_display", action="store_false", default=True,
                        help="Tắt thanh trạng thái trực quan VU Meter / Confidence Bar trên console")

    args = parser.parse_args()

    try:
        asyncio.run(run_app(args))
    except KeyboardInterrupt:
        pass
