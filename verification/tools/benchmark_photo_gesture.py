"""No camera access. Time the selected gesture model's actual JPEG inference adapter.

Run: .MMenv/bin/python -B verification/tools/benchmark_photo_gesture.py --iterations 300
Optional --image path/to/frame.jpg uses a local image; default is synthetic.
"""
import argparse
import base64
import io
import json
from pathlib import Path
import platform
import resource
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.config import load_environment
from backend.services.palm_detector import GestureSettings, create_palm_detector


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iterations', type=int, default=300)
    parser.add_argument('--image', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 10000:
        parser.error('--iterations must be 1..10000')
    import numpy as np
    import onnxruntime as ort
    from PIL import Image
    load_environment()
    settings = GestureSettings.from_env()
    detector = create_palm_detector(settings)
    if args.image:
        with Image.open(args.image) as source:
            image = source.convert('RGB')
            image.thumbnail((640, 640), Image.Resampling.BILINEAR)
    else:
        shape = (360, 640, 3)
        image = Image.fromarray(np.random.default_rng(7).integers(0, 256, shape, dtype=np.uint8))
    output = io.BytesIO()
    image.save(output, 'JPEG', quality=80)
    data_url = 'data:image/jpeg;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
    rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    started = time.perf_counter()
    detector.detect(data_url)
    cold_ms = (time.perf_counter() - started) * 1000
    for _ in range(20):
        detector.detect(data_url)
    latencies = []
    cpu_start, wall_start = time.process_time(), time.perf_counter()
    for _ in range(args.iterations):
        started = time.perf_counter()
        detector.detect(data_url)
        latencies.append((time.perf_counter() - started) * 1000)
    wall, cpu = time.perf_counter() - wall_start, time.process_time() - cpu_start
    board_path = Path('/proc/device-tree/model')
    board = board_path.read_text().strip('\0\n') if board_path.exists() else platform.machine()
    model_files = [Path(settings.model_path)]
    from backend.services.mediapipe_gesture import HANDPOSE_FILENAME
    model_files.append(Path(settings.model_path).with_name(HANDPOSE_FILENAME))
    result = {'board': board, 'platform': platform.platform(), 'python': platform.python_version(),
              'onnxruntime': ort.__version__,
              'engine': type(detector).__name__,
              'providers': ['CPUExecutionProvider'],
              'model': str(Path(settings.model_path).relative_to(Path(__file__).resolve().parents[2]))
                       if Path(settings.model_path).is_relative_to(Path(__file__).resolve().parents[2]) else settings.model_path,
              'model_bytes': sum(path.stat().st_size for path in model_files),
              'model_files': [path.name for path in model_files],
              'threads': settings.threads,
              'image_size': list(image.size),
              'input': 'local image' if args.image else 'synthetic noise (not an accuracy test)',
              'iterations': args.iterations, 'cold_load_and_first_frame_ms': round(cold_ms, 3),
              'jpeg_validate_preprocess_infer_decode_ms': {
                  'mean': round(float(np.mean(latencies)), 3), 'p50': round(float(np.percentile(latencies, 50)), 3),
                  'p95': round(float(np.percentile(latencies, 95)), 3), 'max': round(max(latencies), 3)},
              'process_cpu_seconds': round(cpu, 3), 'wall_seconds': round(wall, 3),
              'estimated_one_core_percent_at_configured_rate': round(cpu / args.iterations / (settings.interval_ms / 1000) * 100, 2),
              'peak_rss_mib': round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2),
              'peak_rss_increase_since_before_detector_mib': round((resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - rss_before) / 1024, 2),
              'limitations': 'No camera, Electron, WebSocket, concurrent STT or end-to-end accuracy measurement.'}
    encoded = json.dumps(result, indent=2, ensure_ascii=False)
    print(encoded)
    if args.output:
        args.output.write_text(encoded + '\n', encoding='utf-8')
    if hasattr(detector, 'close'): detector.close()


if __name__ == '__main__':
    main()
