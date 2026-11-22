"""Per-photo spatial consistency; rejected frames never advance the hold timer."""
import math


def dimensions(box):
    x1, y1, x2, y2 = box
    return (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1


class PalmTracker:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last_box = None
        self.display_size = None
        self.last_at = None
        self.view_id = None
        self.hits = 0
        self.reason = 'no_palm'

    def update(self, detection, now, settings, view_id):
        if (not detection or detection.get('label') != 'palm'
                or not math.isfinite(detection.get('confidence', float('nan')))
                or detection['confidence'] < settings.confidence
                or settings.box_reason(detection.get('box', []))):
            self.reset()
            return None
        box = list(detection['box'])
        cx, cy, width, height = dimensions(box)
        continuous = (self.last_box is not None and self.view_id == view_id
                      and 0 < now - self.last_at <= settings.max_gap)
        if continuous:
            px, py, pw, ph = dimensions(self.last_box)
            scale = max(width / pw, pw / width, height / ph, ph / height)
            shift = math.hypot(cx - px, cy - py) / math.hypot(pw, ph)
            continuous = scale <= settings.max_scale_change and shift <= settings.max_center_shift
        if not continuous:
            self.hits = 0
            self.display_size = (width, height)
        self.last_box, self.last_at, self.view_id = box, now, view_id
        self.hits += 1
        if self.hits < settings.stable_frames:
            self.reason = 'warming_up'
            return None
        alpha = settings.smoothing
        sw = self.display_size[0] * (1 - alpha) + width * alpha
        sh = self.display_size[1] * (1 - alpha) + height * alpha
        self.display_size = (sw, sh)
        # Smooth size only: the center follows the current observation without
        # lag across a capture/cancel boundary. Controls use the raw box below.
        display = [max(0, cx - sw / 2), max(0, cy - sh / 2),
                   min(1, cx + sw / 2), min(1, cy + sh / 2)]
        self.reason = 'stable'
        return {**detection, 'box': display, 'raw_box': box}
