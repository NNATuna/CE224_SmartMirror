#!/usr/bin/env python3
"""Stream a real camera with MediaPipe hand boxes, 21 landmarks and gestures.

Run from the project root:
    .MMenv/bin/python verification/tools/test_palm_camera.py
Then open http://127.0.0.1:8090 and press Ctrl+C in the terminal to stop.

Examples:
    --raw --confidence 0.5       Inspect accepted model boxes before tracking.
    --no-server --frames 60      Bounded camera/model smoke test without a browser.

All detected hands are drawn; Open_Palm is green, other gestures are yellow.
No photo action is triggered. The local MJPEG viewer also works over SSH.
"""
import argparse
import base64
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.config import load_environment
from backend.services.palm_detector import GestureSettings, create_palm_detector
from backend.services.palm_tracking import PalmTracker


VIEWER = """<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Test camera và bàn tay</title><style>
body{margin:0;background:#10151c;color:#e9eef5;font:16px system-ui;text-align:center}
header{padding:14px}h1{font-size:20px;margin:0 0 6px}p{margin:6px}
img{display:block;max-width:100%;max-height:82vh;width:auto;height:auto;margin:auto}
</style><header><h1>Camera · Nhận diện bàn tay xòe</h1>
<p>Đưa bàn tay xòe vào camera để xem bounding box và độ tin cậy.</p>
<p>Đóng bằng Ctrl+C trong terminal. Không tự chụp hay lưu ảnh.</p></header>
<img src="/stream.mjpg" alt="Camera trực tiếp với bounding box bàn tay"></html>""".encode()


class LiveFrames:
    """One latest JPEG shared by viewers, without accumulating a video queue."""
    def __init__(self):
        self.condition = threading.Condition()
        self.jpeg = None
        self.sequence = 0
        self.stopped = False

    def publish(self, jpeg):
        with self.condition:
            self.jpeg = jpeg
            self.sequence += 1
            self.condition.notify_all()

    def close(self):
        with self.condition:
            self.stopped = True
            self.condition.notify_all()


def make_server(port, frames):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path not in ('/', '/stream.mjpg'):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Cache-Control', 'no-store')
            if self.path == '/':
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(VIEWER)))
                self.end_headers()
                self.wfile.write(VIEWER)
                return
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
            self.end_headers()
            self.connection.settimeout(5)
            sequence = 0
            try:
                while True:
                    with frames.condition:
                        frames.condition.wait_for(lambda: frames.stopped or frames.sequence != sequence)
                        if frames.stopped:
                            return
                        jpeg, sequence = frames.jpeg, frames.sequence
                    self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '
                                     + str(len(jpeg)).encode() + b'\r\n\r\n' + jpeg + b'\r\n')
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    return server


def prepare_view(cv2, frame, mirror=True):
    """Keep the complete native camera frame, without rotating or cropping it."""
    return cv2.flip(frame, 1) if mirror else frame.copy()


HAND_CONNECTIONS = ((0,1), (1,2), (2,3), (3,4), (0,5), (5,6), (6,7), (7,8),
                    (5,9), (9,10), (10,11), (11,12), (9,13), (13,14), (14,15),
                    (15,16), (13,17), (0,17), (17,18), (18,19), (19,20))


def draw_overlay(cv2, frame, detection, lines, hands=None):
    height, width = frame.shape[:2]
    for hand in hands if hands is not None else ([detection] if detection else []):
        x1, y1, x2, y2 = hand['box']
        x1, y1 = max(0, int(x1 * width)), max(0, int(y1 * height))
        x2, y2 = min(width - 1, int(x2 * width)), min(height - 1, int(y2 * height))
        color = (80, 240, 100) if hand['label'] in ('palm', 'Open_Palm') else (50, 210, 255)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        label = f"{hand['label']} {hand['confidence']:.0%}"
        cv2.putText(frame, label, (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, .6, color, 2)
        landmarks = hand.get('landmarks', [])
        if len(landmarks) == 21:
            points = [(int(max(0, min(1, point[0])) * (width - 1)),
                       int(max(0, min(1, point[1])) * (height - 1))) for point in landmarks]
            for start, end in HAND_CONNECTIONS:
                cv2.line(frame, points[start], points[end], color, 1)
            for point in points:
                cv2.circle(frame, point, 3, (255, 120, 80), -1)
    # Fit diagnostics on narrow portrait views as well as landscape views.
    scale = min(.55, max(.27, width / 1400))
    for index, line in enumerate(lines):
        position = (8, 20 + index * 22)
        cv2.putText(frame, line, position, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3)
        cv2.putText(frame, line, position, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1)
    return frame


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--camera', type=int, default=0, help='Camera index; default: /dev/video0')
    parser.add_argument('--width', type=int, default=1280, help='Requested sensor width (default: 1280)')
    parser.add_argument('--height', type=int, default=720, help='Requested sensor height (default: 720)')
    parser.add_argument('--fps', type=float, default=15, help='Maximum processing/stream FPS (default: 15)')
    parser.add_argument('--port', type=int, default=8090)
    parser.add_argument('--no-mirror', action='store_true', help='Disable the default mirror reflection')
    parser.add_argument('--confidence', type=float, help='Override PHOTO_GESTURE_CONFIDENCE')
    parser.add_argument('--model', type=Path, help='Override MediaPipe palm ONNX; keep landmark model in the same folder')
    parser.add_argument('--raw', action='store_true', help='Draw accepted detections without temporal tracking')
    parser.add_argument('--frames', type=int, default=0, help='Stop after N frames; 0 runs until Ctrl+C')
    parser.add_argument('--no-server', action='store_true', help='Run without the browser stream (requires --frames)')
    parser.add_argument('--output', type=Path, help='Explicitly save the last annotated frame as JPEG')
    args = parser.parse_args(argv)
    if not (0 <= args.camera and 128 <= args.width <= 4096 and 128 <= args.height <= 4096):
        parser.error('Camera must be >= 0; width/height must be 128..4096')
    if not (0 < args.fps <= 60 and 1 <= args.port <= 65535 and args.frames >= 0):
        parser.error('FPS must be > 0 and <= 60; port 1..65535; frames >= 0')
    if args.confidence is not None and not 0 < args.confidence <= 1:
        parser.error('Confidence must be > 0 and <= 1')
    if args.no_server and not args.frames:
        parser.error('--no-server requires --frames N to bound the test')
    if args.output and args.output.suffix.lower() not in ('.jpg', '.jpeg'):
        parser.error('--output must end in .jpg or .jpeg')
    return args


def run(args):
    import cv2
    import numpy as np

    load_environment()
    settings = GestureSettings.from_env()
    settings = replace(settings, confidence=args.confidence if args.confidence is not None else settings.confidence,
                       model_path=str(args.model.resolve()) if args.model else settings.model_path)
    if not Path(settings.model_path).is_file():
        raise RuntimeError(f'Model khong ton tai: {settings.model_path}')
    detector, tracker = create_palm_detector(settings), PalmTracker()
    # Load/validate the real model before acquiring camera or exposing the stream.
    ok, warmup = cv2.imencode('.jpg', np.zeros((128, 128, 3), dtype=np.uint8))
    if not ok:
        raise RuntimeError('Khong encode duoc JPEG')
    detector.detect('data:image/jpeg;base64,' + base64.b64encode(warmup).decode('ascii'))
    frames = LiveFrames()
    server = thread = cap = None
    count = inferences = palms = 0
    last_jpeg = None
    started = time.monotonic()
    try:
        if not args.no_server:
            server = make_server(args.port, frames)
        backend = cv2.CAP_V4L2 if sys.platform.startswith('linux') else cv2.CAP_ANY
        cap = cv2.VideoCapture(args.camera, backend)
        if not cap.isOpened():
            raise RuntimeError('Khong mo duoc camera. Kiem tra USB/quyen truy cap va dong camera trong MagicMirror.')
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            print(f'Mo trinh duyet: http://127.0.0.1:{args.port}', flush=True)
        print(f'Model: {settings.model_path}\nDetector: {type(detector).__name__}\nConfidence: {settings.confidence}; '
              f'tracking: {not args.raw}; inference interval: {settings.interval_ms} ms', flush=True)
        print('Dua BAN TAY XOE vao camera. Ctrl+C de thoat. Khong tu chup/luu anh.', flush=True)
        next_inference = 0.0
        last_inference_at = 0.0
        detection = None
        details = {'label': '-', 'confidence': 0, 'reason': 'waiting'}
        infer_ms = 0.0
        fps = 0.0
        sample_started = time.monotonic()
        sample_count = 0
        while not args.frames or count < args.frames:
            tick = time.monotonic()
            ok, source = cap.read()
            if not ok or source is None:
                raise RuntimeError('Khong doc duoc frame. Camera co the dang bi ung dung khac su dung.')
            frame = prepare_view(cv2, source, not args.no_mirror)
            height, width = frame.shape[:2]
            now = time.monotonic()
            if now >= next_inference:
                infer_started = time.perf_counter()
                ratio = min(1.0, 640 / max(width, height))
                size = (max(32, round(width * ratio)), max(32, round(height * ratio)))
                small = cv2.resize(frame, size, interpolation=cv2.INTER_LINEAR)
                ok, encoded = cv2.imencode('.jpg', small, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if not ok:
                    raise RuntimeError('Khong encode duoc frame nhan dien')
                details = detector.detect('data:image/jpeg;base64,' + base64.b64encode(encoded).decode('ascii'),
                                          diagnostics=True)
                last_inference_at = now
                detection = details['detection']
                if not args.raw:
                    detection = tracker.update(detection, now, settings, f'{width}x{height}')
                infer_ms = (time.perf_counter() - infer_started) * 1000
                next_inference = now + settings.interval_ms / 1000
                inferences += 1
                palms += detection is not None
            count += 1
            sample_count += 1
            if count == 1:
                print(f'Camera thuc te: {source.shape[1]}x{source.shape[0]}; view: {width}x{height}', flush=True)
            if now - sample_started >= 1:
                fps = sample_count / (now - sample_started)
                status = 'PALM' if detection else details['reason']
                print(f'FPS {fps:.1f} | infer {infer_ms:.1f} ms | {status} | '
                      f"model={details['label']} {details['confidence']:.1%}", flush=True)
                sample_started, sample_count = now, 0
            # Do not keep drawing an old box if processing stalls.
            visible = detection if time.monotonic() - last_inference_at <= settings.max_gap else None
            if visible:
                status = 'palm'
            elif details['detection'] and not args.raw:
                status = tracker.reason
            else:
                status = details['reason']
            draw_overlay(cv2, frame, visible, [f'{width}x{height} | FPS {fps:.1f} | infer {infer_ms:.1f} ms',
                         f"model: {details['label']} {details['confidence']:.0%} | {status}"],
                         hands=details.get('hands') if time.monotonic() - last_inference_at <= settings.max_gap
                         else [])
            ok, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not ok:
                raise RuntimeError('Khong encode duoc video stream')
            last_jpeg = jpeg.tobytes()
            frames.publish(last_jpeg)
            time.sleep(max(0, 1 / args.fps - (time.monotonic() - tick)))
    except KeyboardInterrupt:
        print('\nDa dung.', flush=True)
    finally:
        frames.close()
        if cap is not None:
            cap.release()
        if hasattr(detector, 'close'):
            detector.close()
        if thread:
            server.shutdown()
            thread.join(timeout=2)
        if server:
            server.server_close()
        if args.output and last_jpeg:
            args.output.write_bytes(last_jpeg)
            print(f'Da luu frame cuoi: {args.output}', flush=True)
        print(f'Frames: {count}; inference: {inferences}; palm results: {palms}; '
              f'time: {time.monotonic() - started:.1f}s', flush=True)


def main():
    args = parse_args()
    try:
        run(args)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        print(f'Loi: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
