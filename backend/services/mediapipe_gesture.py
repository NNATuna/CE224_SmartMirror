"""OpenCV Zoo MediaPipe ONNX palm + hand landmarks on local CPU images.

Hand presence is predicted by the model. Open_Palm is a geometric rule on the
21 predicted joints (five extended fingers), not a trained gesture classifier.
"""
import io
import math
import threading
from pathlib import Path
from types import SimpleNamespace


HANDPOSE_FILENAME = 'handpose_estimation_mediapipe_2023feb.onnx'


def extended_fingers(points):
    """Joint angles and wrist distances are independent of hand image rotation."""
    import numpy as np
    points = np.asarray(points, dtype=float)
    def angle(a, b, c):
        u, v = points[a] - points[b], points[c] - points[b]
        denominator = np.linalg.norm(u) * np.linalg.norm(v)
        if denominator < 1e-9: return 0.0
        return float(np.degrees(np.arccos(np.clip(np.dot(u, v) / denominator, -1, 1))))
    def distance(a, b): return float(np.linalg.norm(points[a] - points[b]))
    thumb = angle(1, 2, 3) >= 125 and angle(2, 3, 4) >= 140
    fingers = [thumb]
    for mcp, pip, dip, tip in ((5,6,7,8), (9,10,11,12), (13,14,15,16), (17,18,19,20)):
        fingers.append(angle(mcp, pip, dip) >= 145 and angle(pip, dip, tip) >= 140
                       and distance(0, tip) > distance(0, pip) * 1.05)
    return fingers


class ONNXHandRecognizer:
    def __init__(self, model_path, threads=1):
        from backend.services.mediapipe_onnx_models import MPPalmDet, MPHandPose
        for path in (Path(model_path), Path(model_path).with_name(HANDPOSE_FILENAME)):
            if not path.is_file():
                raise FileNotFoundError(f'MediaPipe ONNX model missing: {path}')
        self.palm = MPPalmDet(str(model_path), scoreThreshold=.5, threads=threads)
        self.pose = MPHandPose(str(Path(model_path).with_name(HANDPOSE_FILENAME)), confThreshold=.5, threads=threads)
        if (self.palm.model.session.get_inputs()[0].shape != [1,192,192,3]
                or self.pose.model.session.get_inputs()[0].shape != [1,224,224,3]):
            raise ValueError('Unsupported MediaPipe ONNX input contract')

    def recognize(self, rgb):
        import cv2
        import numpy as np
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        height, width = bgr.shape[:2]
        palms = self.palm.infer(bgr)
        result = SimpleNamespace(hand_landmarks=[], gestures=[], handedness=[])
        # A bounded number of hands prevents an expensive landmark pass over noise.
        for palm in sorted(palms, key=lambda item: item[-1], reverse=True)[:2]:
            if not np.isfinite(palm).all(): continue
            left, top, right, bottom = palm[:4]
            if min(right, width) <= max(0, left) or min(bottom, height) <= max(0, top): continue
            try:
                hand = self.pose.infer(bgr, palm.copy())
            except cv2.error:
                # Reject a degenerate rotated crop without disabling the whole session.
                continue
            if hand is None or not np.isfinite(hand).all(): continue
            points = hand[4:67].reshape(21, 3) / [width, height, max(width, height)]
            # The metric-space joints preserve geometry under camera aspect changes.
            fingers = extended_fingers(hand[67:130].reshape(21, 3))
            label = 'Open_Palm' if all(fingers) else 'Hand'
            score = float(min(palm[-1], hand[-1]))
            result.hand_landmarks.append([SimpleNamespace(x=p[0], y=p[1], z=p[2]) for p in points])
            result.gestures.append([SimpleNamespace(category_name=label, score=score)])
            result.handedness.append([SimpleNamespace(category_name='Right' if hand[130] >= .5 else 'Left')])
        return result

    def close(self):
        self.palm = self.pose = None


class MediaPipePalmDetector:
    def __init__(self, settings):
        self.settings = settings
        self._recognizer = None
        self._lock = threading.Lock()

    def _load(self):
        self._recognizer = ONNXHandRecognizer(self.settings.model_path, self.settings.threads)

    def evaluate(self, result):
        """Expose all hands to diagnostics; only valid Open_Palm controls photos."""
        hands = []
        for index, landmarks in enumerate(result.hand_landmarks):
            if len(landmarks) != 21:
                continue
            points = [[float(point.x), float(point.y), float(point.z)] for point in landmarks]
            if not all(math.isfinite(value) for point in points for value in point):
                continue
            categories = result.gestures[index] if index < len(result.gestures) else []
            if not categories:
                continue
            category = max(categories, key=lambda item: item.score)
            score = float(category.score)
            if not math.isfinite(score) or not 0 <= score <= 1:
                continue
            label = category.category_name or 'None'
            xs, ys = [point[0] for point in points], [point[1] for point in points]
            raw_box = [min(xs), min(ys), max(xs), max(ys)]
            reason = self.settings.box_reason(raw_box)
            if reason is None:
                reason = ('not_palm' if label != 'Open_Palm' else
                          'low_confidence' if score < self.settings.confidence else 'accepted')
            box = [max(0.0, min(1.0, value)) for value in raw_box]
            handedness = result.handedness[index] if index < len(result.handedness) else []
            hands.append({'label': label, 'confidence': score, 'box': box, 'raw_box': raw_box,
                          'landmarks': points, 'reason': reason,
                          'handedness': handedness[0].category_name if handedness else ''})
        accepted = [hand for hand in hands if hand['reason'] == 'accepted']
        chosen = max(accepted or hands, key=lambda hand: hand['confidence'], default=None)
        if chosen is None:
            return {'label': 'none', 'confidence': 0.0, 'reason': 'no_hand', 'detection': None, 'hands': []}
        detection = None
        if chosen['reason'] == 'accepted':
            detection = {key: chosen[key] for key in ('confidence', 'box', 'landmarks', 'handedness')}
            detection['label'] = 'palm'  # Existing hold/region protocol remains compatible.
        return {'label': chosen['label'], 'confidence': chosen['confidence'], 'reason': chosen['reason'],
                'confidence_kind': 'hand_presence', 'gesture_rule': 'five_extended_fingers',
                'raw_box': chosen['raw_box'], 'detection': detection, 'hands': hands}

    def detect(self, data_url, *, diagnostics=False):
        import numpy as np
        from PIL import Image
        from backend.transport.protocol import decode_image
        if not self._lock.acquire(blocking=False):
            raise RuntimeError('Palm detector busy')
        try:
            raw = decode_image(data_url, max_pixels=640 * 640)
            with Image.open(io.BytesIO(raw)) as image:
                if not (32 <= image.width <= 640 and 32 <= image.height <= 640):
                    raise ValueError('Expected gesture frame with each side in 32..640')
                rgb = np.ascontiguousarray(image.convert('RGB'), dtype=np.uint8)
            if self._recognizer is None:
                self._load()
            result = self.evaluate(self._recognizer.recognize(rgb))
            if self.settings.debug:
                print(f"[MediaPipe gesture] {result['label']} {result['confidence']:.3f} {result['reason']}")
            return result if diagnostics else result['detection']
        finally:
            self._lock.release()

    def close(self):
        with self._lock:
            if self._recognizer is not None:
                self._recognizer.close()
                self._recognizer = None
