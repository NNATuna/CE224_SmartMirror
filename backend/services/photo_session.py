"""Photo capture ownership is independent of individual spoken commands."""
from dataclasses import dataclass, field
import threading
from uuid import uuid4
from backend.utils.execution import Deadline, setting
from backend.services.palm_detector import GestureSettings, PalmHold
from backend.services.palm_tracking import PalmTracker


@dataclass(eq=False)
class PhotoSession:
    session_id: str = field(default_factory=lambda: uuid4().hex)
    deadline: object = field(default_factory=lambda: Deadline(setting('PHOTO_TIMEOUT', 60)))
    owner_id: str = None
    state: str = 'opening'
    capture_source: str = 'frontend'
    cancelled: threading.Event = field(default_factory=threading.Event)
    lock: object = field(default_factory=threading.RLock)
    task: object = None
    timeout_task: object = None
    filename: str = None
    share_result: object = None
    gesture_settings: object = field(default_factory=GestureSettings.from_env)
    gesture_hold: object = field(default_factory=PalmHold)
    gesture_tracker: object = field(default_factory=PalmTracker)
    gesture_frame_id: int = -1
    gesture_busy: bool = False
    gesture_unavailable: bool = False
    gesture_last_received: float = 0.0

    def reset_gesture(self):
        self.gesture_hold.reset()
        self.gesture_tracker.reset()
