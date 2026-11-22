"""Versioned client command boundary and decoded image validation."""
import base64
import io
import time
from collections import deque

VERSION = 1
ACTIONS = {'MEDIA_PLAYBACK', 'PHOTO_PREVIEW_READY', 'PHOTO_CAPTURE_STARTED', 'CLIENT_PHOTO_CAPTURED',
           'TRIGGER_BACKEND_CAPTURE', 'CANCEL_PHOTO', 'TRIGGER_BACKEND_VISION', 'CLIENT_VISION_FRAME',
           'STOP_SPEAKING', 'INTERRUPT', 'STOP_TTS', 'PING', 'UI_APPLIED', 'PHOTO_GESTURE_FRAME'}
PHOTO_ACTIONS = {'PHOTO_PREVIEW_READY', 'PHOTO_CAPTURE_STARTED', 'CLIENT_PHOTO_CAPTURED',
                 'TRIGGER_BACKEND_CAPTURE', 'CANCEL_PHOTO', 'PHOTO_GESTURE_FRAME'}

class ProtocolError(ValueError):
    pass

def validate_command(data):
    if not isinstance(data, dict) or type(data.get('version', VERSION)) is not int or data.get('version', VERSION) != VERSION:
        raise ProtocolError('unsupported_message')
    action = data.get('action') or data.get('type')
    if action not in ACTIONS:
        raise ProtocolError('unknown_action')
    data = dict(data, action=action)
    for field in ('request_id', 'message_id', 'photo_session_id', 'playback_id', 'media_id', 'source_id'):
        if field in data and data[field] is not None and (not isinstance(data[field], str) or len(data[field]) > 128):
            raise ProtocolError('invalid_identifier')
    if action == 'UI_APPLIED' and data.get('phase', 'feedback') not in ('feedback', 'result'):
        raise ProtocolError('invalid_ui_phase')
    if action == 'UI_APPLIED' and (type(data.get('seq')) is not int or data['seq'] < 0):
        raise ProtocolError('invalid_sequence')
    if action == 'PHOTO_PREVIEW_READY' and type(data.get('success')) is not bool:
        raise ProtocolError('invalid_preview_status')
    if action in PHOTO_ACTIONS and not data.get('photo_session_id'):
        raise ProtocolError('missing_photo_session')
    if action == 'PHOTO_GESTURE_FRAME':
        if type(data.get('frame_id')) is not int or not 0 <= data['frame_id'] < 2**53:
            raise ProtocolError('invalid_frame_id')
        if not isinstance(data.get('view_id'), str) or not 1 <= len(data['view_id']) <= 80:
            raise ProtocolError('invalid_view_id')
        value = data.get('data_url')
        if not isinstance(value, str) or len(value) > 384 * 1024 or not value.startswith('data:image/jpeg;base64,'):
            raise ProtocolError('invalid_gesture_frame')
    if action == 'MEDIA_PLAYBACK':
        if data.get('state') not in ('loading', 'playing', 'paused', 'error', 'ended', 'stopped', 'waiting', 'buffering'):
            raise ProtocolError('invalid_media_state')
        if not data.get('playback_id'):
            raise ProtocolError('missing_playback_id')
    if action in ('CLIENT_PHOTO_CAPTURED', 'CLIENT_VISION_FRAME'):
        value = data.get('data_url')
        if not isinstance(value, str) or len(value) > 6 * 1024 * 1024:
            raise ProtocolError('invalid_image')
    return data

def decode_image(data_url, max_pixels=12_000_000):
    from PIL import Image
    if not isinstance(data_url, str) or not data_url.startswith(('data:image/jpeg;base64,', 'data:image/png;base64,')):
        raise ProtocolError('invalid_image_type')
    try:
        encoded = data_url.split(',', 1)[1]
        if len(encoded) > 6 * 1024 * 1024:
            raise ValueError()
        raw = base64.b64decode(encoded, validate=True)
        if not raw or len(raw) > 4 * 1024 * 1024:
            raise ValueError()
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in ('JPEG', 'PNG') or image.width * image.height > max_pixels:
                raise ValueError()
            expected = 'JPEG' if data_url.startswith('data:image/jpeg') else 'PNG'
            if image.format != expected:
                raise ValueError()
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
        return raw
    except Exception as exc:
        raise ProtocolError('invalid_image') from exc

class RateLimit:
    def __init__(self, count=60, seconds=10):
        self.events = deque()
        self.count, self.seconds = count, seconds

    def accept(self):
        now = time.monotonic()
        while self.events and self.events[0] <= now - self.seconds:
            self.events.popleft()
        if len(self.events) >= self.count:
            return False
        self.events.append(now)
        return True
