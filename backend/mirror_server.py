"""Backend facade: construct shared resources and assemble feature modules.

Existing entry points continue to import MirrorBackend from this module.
"""

import asyncio
import os
import sys
from typing import Any, Dict, Optional, Set, Tuple

import websockets

# Keep the existing UTF-8 console setup at the application boundary.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from backend.config import Settings
from backend.controllers.request_session import RuntimeStateOwner
from backend.controllers.lifecycle import LifecycleMixin
from backend.services.telemetry import Metrics
from backend.transport.access import AccessPolicy
from backend.hardware.camera_service import RealCamera
from backend.hardware.display_manager import DisplayManager
from backend.hardware.volume_control import VolumeControl
from backend.voice.audio_recorder import RealMicrophone
from backend.voice.tts_service import get_tts_engine
from backend.ai.gemini_router import AIEngine
from backend.utils.network import get_lan_ip
from backend.controllers.conversation_controller import ConversationControllerMixin
from backend.controllers.microphone_controller import MicrophoneControllerMixin
from backend.controllers.state_controller import StateControllerMixin
from backend.services.image_search_service import ImageSearchServiceMixin
from backend.services.media_service import MediaServiceMixin
from backend.services.photo_service import PhotoServiceMixin
from backend.services.weather_service import WeatherServiceMixin
from backend.transport.http_server import PhotoHTTPServerMixin
from backend.transport.websocket_server import WebSocketServerMixin


class MirrorBackend(
    RuntimeStateOwner,
    LifecycleMixin,
    WebSocketServerMixin,
    PhotoHTTPServerMixin,
    MicrophoneControllerMixin,
    StateControllerMixin,
    ConversationControllerMixin,
    PhotoServiceMixin,
    MediaServiceMixin,
    WeatherServiceMixin,
    ImageSearchServiceMixin,
):
    """Shared state and resources for the mirror's network and feature modules."""

    def __init__(self, host: Optional[str] = None, port: int = 8085, http_port: Optional[int] = None, *, resources=None):
        resources = resources or {}
        def resource(name, factory):
            return resources[name] if name in resources else factory()
        self.access = AccessPolicy(Settings.from_env(host))
        self.host = self.access.settings.host
        self._outboxes = {}
        self._sequence = 0
        self._smart_home = None
        self._closing = False
        self.metrics = Metrics()
        self.port = port
        self.http_port = http_port or int(os.getenv("PHOTO_HTTP_PORT", "8086"))
        self.lan_ip = get_lan_ip()
        self.clients: Set[websockets.WebSocketServerProtocol] = set()
        self._client_ids = {}
        self._photo_session = None
        self.server = None
        self._http_runner = None
        self._http_site = None
        self.current_state = 0
        self.current_sub_state = "idle"
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._request = None
        self._speech_id = None
        self.volume_control = resource('volume', VolumeControl)
        self.device_adapter = resources.get('devices')
        self._last_intent = None
        self._media_sources = {}
        self._media_playback = None

        # Khởi tạo thiết bị phần cứng thật & Trí tuệ nhân tạo Gemini
        self.camera = resource('camera', lambda: RealCamera() if RealCamera else None)
        self.display = resource('display', lambda: DisplayManager() if DisplayManager else None)
        self.mic: Optional[RealMicrophone] = None
        self.ai: Optional[AIEngine] = resource('ai', lambda: AIEngine() if AIEngine else None)
        self.tts = resource('tts', get_tts_engine)
        if self.tts:
            def _tts_amp_bridge(val: float):
                if self._loop and self._loop.is_running():
                    asyncio.run_coroutine_threadsafe(self._send_tts_amplitude(val, self._speech_id), self._loop)
            self.tts.set_amplitude_callback(_tts_amp_bridge)

        # Trạng thái chờ tạo dáng chụp ảnh
        self.photo_mode_active = False
        self._photo_timeout_task: Optional[asyncio.Task] = None
        self._listen_timeout_task: Optional[asyncio.Task] = None

        # Bộ đệm URL luồng phát nhạc trực tiếp (Streaming Cache)
        self._stream_cache: Dict[str, Tuple[Dict[str, Any], float]] = {}
