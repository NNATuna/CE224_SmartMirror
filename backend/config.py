"""Repository configuration entry point. Environment variables always win."""
import os
from dataclasses import dataclass
from urllib.parse import urlsplit
from backend.paths import BACKEND_DIR, PROJECT_ROOT

def load_environment():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    env_file = BACKEND_DIR / '.env'
    load_dotenv(env_file if env_file.exists() else PROJECT_ROOT / '.env', override=False)

load_environment()

def csv_setting(name, default):
    return tuple(value.strip() for value in os.getenv(name, default).split(',') if value.strip())

@dataclass(frozen=True)
class Settings:
    host: str
    http_host: str
    token: str
    origins: tuple
    max_clients: int = 8
    max_message: int = 6 * 1024 * 1024

    @classmethod
    def from_env(cls, host=None):
        from backend.services.dashboard_agent import DashboardSettings
        from backend.services.photo_sharing import validate_r2
        DashboardSettings.from_env()
        validate_r2()
        from backend.services.palm_detector import GestureSettings
        GestureSettings.from_env()
        host = host or os.getenv('BACKEND_HOST', '127.0.0.1')
        http_host = os.getenv('PHOTO_HTTP_HOST', '127.0.0.1')
        token = os.getenv('BACKEND_TOKEN', '')
        if token and len(token) < 32:
            raise ValueError('BACKEND_TOKEN must have at least 32 characters')
        if host not in ('127.0.0.1', '::1', 'localhost') and len(token) < 32:
            raise ValueError('LAN control requires BACKEND_TOKEN with at least 32 characters')
        signing_key = os.getenv('PHOTO_SIGNING_KEY', '')
        if signing_key and len(signing_key) < 32:
            raise ValueError('PHOTO_SIGNING_KEY must have at least 32 characters')
        import math
        for name in ('PHOTO_LINK_TTL', 'MIC_MAX_SPEECH_SECONDS'):
            value = float(os.getenv(name, '1'))
            if not math.isfinite(value) or value <= 0: raise ValueError('Invalid ' + name)
        for name in ('PHOTO_RETENTION_DAYS', 'PHOTO_MIN_FREE_MB', 'TTS_CACHE_TTL_DAYS', 'TTS_CACHE_MAX_MB',
                     'MUSIC_CACHE_TTL_DAYS', 'MUSIC_CACHE_MAX_MB', 'MIC_WAKE_GUARD_SECONDS'):
            value = float(os.getenv(name, '0'))
            if not math.isfinite(value) or value < 0: raise ValueError('Invalid ' + name)
        for name in ('PHOTO_MIN_FREE_MB', 'TTS_CACHE_MAX_MB', 'MUSIC_CACHE_MAX_MB', 'PHOTO_LINK_TTL'):
            int(os.getenv(name, '1'))
        for name in ('PHOTO_PUBLIC_BASE_URL', 'CALENDAR_ICAL_URL'):
            value = os.getenv(name, '')
            if value:
                parsed = urlsplit(value)
                if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username or parsed.password or parsed.fragment:
                    raise ValueError('Invalid ' + name)
                if name == 'CALENDAR_ICAL_URL' and parsed.scheme != 'https': raise ValueError('Calendar requires HTTPS')
        from zoneinfo import ZoneInfo
        ZoneInfo(os.getenv('MIRROR_TIMEZONE', 'Asia/Ho_Chi_Minh'))
        origins = csv_setting('BACKEND_ALLOWED_ORIGINS', 'http://localhost:8080,http://127.0.0.1:8080')
        for origin in origins:
            parsed = urlsplit(origin)
            if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
                raise ValueError('BACKEND_ALLOWED_ORIGINS must contain exact HTTP(S) origins')
        return cls(host, http_host, token, origins)
