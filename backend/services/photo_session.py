"""Photo capture ownership is independent of individual spoken commands."""
from dataclasses import dataclass, field
import threading
from uuid import uuid4
from backend.utils.execution import Deadline, setting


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
