"""Minimal request ownership shared by controllers and transport."""

import asyncio
from contextvars import ContextVar
from dataclasses import dataclass, field
import threading
from uuid import uuid4


current_request = ContextVar("mirror_request", default=None)


@dataclass(eq=False)
class RequestSession:
    request_id: str = field(default_factory=lambda: uuid4().hex)
    cancelled: threading.Event = field(default_factory=threading.Event)
    deadline: object = None
    cancellation_signal: object = field(default_factory=asyncio.Event)
    task: object = None
    tasks: set = field(default_factory=set)
    presentation: dict = field(default_factory=dict)


@dataclass
class RuntimeState:
    state: int = 0
    sub_state: str = 'idle'
    request: object = None
    speech_id: object = None
    photo: object = None
    media: object = None
    smart_home: object = None

class RuntimeStateOwner:
    def _state_get(self, name):
        if not hasattr(self, 'runtime'): self.runtime = RuntimeState()
        return getattr(self.runtime, name)

    def _state_set(self, name, value):
        if not hasattr(self, 'runtime'): self.runtime = RuntimeState()
        setattr(self.runtime, name, value)


def state_property(name):
    return property(lambda self: self._state_get(name), lambda self, value: self._state_set(name, value))

for public, internal in {'current_state': 'state', 'current_sub_state': 'sub_state', '_request': 'request',
                         '_speech_id': 'speech_id', '_photo_session': 'photo', '_media_playback': 'media',
                         '_smart_home': 'smart_home'}.items():
    setattr(RuntimeStateOwner, public, state_property(internal))
