"""MediaPipe photo gesture configuration and continuous hold timing."""
from dataclasses import dataclass
import math
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = ROOT / 'models/gesture/palm_detection_mediapipe_2023feb.onnx'


@dataclass(frozen=True)
class GestureSettings:
    enabled: bool = True
    model_path: str = str(DEFAULT_MODEL)
    confidence: float = 0.6
    hold_seconds: float = 3.0
    center_width: float = 0.5
    center_height: float = 0.5
    edge_width: float = 0.18
    interval_ms: int = 200
    max_gap: float = 0.65
    threads: int = 1
    countdown: int = 5
    min_box_area: float = 0.003
    max_box_area: float = 0.35
    max_box_side: float = 0.98
    max_box_aspect: float = 4.0
    min_box_visibility: float = 0.85
    stable_frames: int = 3
    max_scale_change: float = 1.6
    max_center_shift: float = 0.75
    smoothing: float = 0.6
    debug: bool = False

    @classmethod
    def from_env(cls):
        values = {}
        for name in cls.__dataclass_fields__:
            raw = os.getenv('PHOTO_GESTURE_' + name.upper())
            if raw is None:
                continue
            if name in ('enabled', 'debug'):
                if raw.lower() not in ('true', 'false', '1', '0'):
                    raise ValueError('Invalid PHOTO_GESTURE_' + name.upper())
                values[name] = raw.lower() in ('true', '1')
            elif name == 'model_path':
                path = Path(raw).expanduser()
                values[name] = str(path if path.is_absolute() else ROOT / path)
            else:
                values[name] = int(raw) if name in ('interval_ms', 'threads', 'countdown', 'stable_frames') else float(raw)
        result = cls(**values)
        numeric = (result.confidence, result.hold_seconds, result.center_width,
                   result.center_height, result.edge_width, result.max_gap, result.min_box_area,
                   result.max_box_area, result.max_box_side, result.max_box_aspect,
                   result.min_box_visibility, result.max_scale_change, result.max_center_shift,
                   result.smoothing)
        if not all(math.isfinite(v) for v in numeric):
            raise ValueError('Gesture settings must be finite')
        if not (0 < result.confidence <= 1 and 0.25 <= result.hold_seconds <= 30
                and 0 < result.edge_width < 0.5
                and 0 < result.center_width < 1 - 2 * result.edge_width
                and 0 < result.center_height < 1 - 2 * result.edge_width
                and 200 <= result.interval_ms <= 1000
                and result.interval_ms / 1000 < result.max_gap <= 2
                and 1 <= result.threads <= 4 and 1 <= result.countdown <= 10):
            raise ValueError('Invalid or overlapping photo gesture regions/timing')
        if not (0 < result.min_box_area < result.max_box_area <= 1
                and 0 < result.max_box_side <= 1 and 1 < result.max_box_aspect <= 10
                and 0 < result.min_box_visibility <= 1 and 1 <= result.stable_frames <= 10
                and 1 < result.max_scale_change <= 4 and 0 < result.max_center_shift <= 2
                and 0 < result.smoothing <= 1):
            raise ValueError('Invalid photo gesture box/tracking settings')
        return result

    def public(self):
        return {**{key: getattr(self, key) for key in (
            'enabled', 'confidence', 'hold_seconds', 'center_width', 'center_height',
            'edge_width', 'interval_ms', 'max_gap', 'countdown')},
            'frame_size': 640}

    def region(self, box):
        x1, y1, x2, y2 = box
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        if abs(x - 0.5) <= self.center_width / 2 and abs(y - 0.5) <= self.center_height / 2:
            return 'capture'
        if min(x, y, 1 - x, 1 - y) <= self.edge_width:
            return 'cancel'
        return None  # Neutral gap between the two controls.

    def box_reason(self, box):
        """Validate the raw regression before clipping can conceal a huge box."""
        if len(box) != 4 or not all(math.isfinite(v) for v in box):
            return 'invalid_box'
        x1, y1, x2, y2 = box
        w, h = x2 - x1, y2 - y1
        if w <= 0 or h <= 0:
            return 'invalid_box'
        if w * h < self.min_box_area:
            return 'box_too_small'
        if w * h > self.max_box_area or max(w, h) > self.max_box_side:
            return 'box_too_large'
        if max(w / h, h / w) > self.max_box_aspect:
            return 'box_aspect'
        visible_w = max(0, min(1, x2) - max(0, x1))
        visible_h = max(0, min(1, y2) - max(0, y1))
        if visible_w * visible_h / (w * h) < self.min_box_visibility:
            return 'box_outside_image'
        return None


class PalmHold:
    """Consecutive observations only: a missing/changed zone or stale frame resets."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.region = None
        self.started = None
        self.last = None
        self.view_id = None

    def update(self, detection, now, settings, view_id, allow_capture=True):
        region = settings.region(detection['box']) if detection else None
        if region == 'capture' and not allow_capture:
            region = None
        if region is None:
            self.reset()
            return None, 0.0, False
        if (region != self.region or self.last is None or now - self.last > settings.max_gap
                or now < self.last or view_id != self.view_id):
            self.started = now
        self.region, self.last, self.view_id = region, now, view_id
        elapsed = max(0.0, now - self.started)
        return region, min(1.0, elapsed / settings.hold_seconds), elapsed >= settings.hold_seconds


def create_palm_detector(settings):
    if Path(settings.model_path).suffix != '.onnx':
        raise ValueError('MediaPipe palm model must be an ONNX file')
    from backend.services.mediapipe_gesture import MediaPipePalmDetector
    return MediaPipePalmDetector(settings)
