"""Inspect one local frame, including rejected palm boxes, without opening a camera.

Full camera image: --image photo.jpg
Exact live JPEG: --image model-frame.jpg --model-frame
No files are created unless --save-frame or --output is explicitly provided.
"""
import argparse
import base64
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.config import load_environment
from backend.services.palm_detector import GestureSettings, create_palm_detector


def prepare_frame(source, mirror=True, max_size=640):
    """Keep the full sensor frame and mirror it like the uncropped live view."""
    from PIL import Image, ImageOps
    image = source.convert('RGB')
    if mirror:
        image = ImageOps.mirror(image)
    ratio = min(1.0, max_size / max(image.size))
    size = (max(32, round(image.width * ratio)), max(32, round(image.height * ratio)))
    return image.resize(size, Image.Resampling.BILINEAR)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--mirror', action=argparse.BooleanOptionalAction, default=True,
                        help='Mirror a full raw camera image like the live preview')
    parser.add_argument('--model-frame', action='store_true', help='Replay a model JPEG without crop/resize/mirror')
    parser.add_argument('--save-frame', type=Path, help='Explicitly save the model JPEG inspected')
    parser.add_argument('--output', type=Path, help='Write diagnostic JSON as well as stdout')
    args = parser.parse_args()
    from PIL import Image
    if args.model_frame and not args.mirror:
        parser.error('--model-frame replays bytes directly; do not combine with mirror options')
    load_environment()
    settings = GestureSettings.from_env()
    max_size = settings.public()['frame_size']
    with Image.open(args.image) as source:
        if args.model_frame:
            valid_size = all(32 <= side <= 640 for side in source.size)
            if not valid_size or source.format != 'JPEG':
                parser.error('--model-frame requires a JPEG within the selected model input dimensions')
            content = args.image.read_bytes()
        else:
            image = prepare_frame(source, args.mirror, max_size=max_size)
            buffer = io.BytesIO()
            image.save(buffer, 'JPEG', quality=80)
            content = buffer.getvalue()
    detector = create_palm_detector(settings)
    try:
        result = detector.detect('data:image/jpeg;base64,' + base64.b64encode(content).decode(), diagnostics=True)
    finally:
        if hasattr(detector, 'close'): detector.close()
    result['model'] = settings.model_path
    result['region'] = settings.region(result['detection']['box']) if result['detection'] else None
    result['note'] = 'Single-frame diagnosis only; live controls also require spatial stability and a full hold.'
    encoded = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
    print(encoded)
    if args.save_frame: args.save_frame.write_bytes(content)
    if args.output: args.output.write_text(encoded + '\n', encoding='utf-8')


if __name__ == '__main__': main()
