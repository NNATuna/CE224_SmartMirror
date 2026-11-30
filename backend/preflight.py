"""Offline installation checks. Never opens a device or calls a provider."""
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from backend.config import Settings
from backend.paths import MODELS_DIR, model_path
from backend.utils.dates import mirror_timezone

def inspect():
    core = ('websockets', 'aiohttp', 'dotenv', 'google.genai', 'numpy', 'requests',
            'speech_recognition', 'yt_dlp', 'icalendar', 'recurring_ical_events', 'gtts', 'PIL', 'qrcode')
    hardware = ('sounddevice', 'cv2', 'scipy', 'onnxruntime', 'openwakeword', 'sherpa_onnx')
    def available(name):
        try: return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError): return False
    import os
    stt_models = model_path(os.getenv('STT_MODEL_DIR') or MODELS_DIR / 'stt')
    wake_model = model_path(os.getenv('WAKEWORD_MODEL_PATH') or MODELS_DIR / 'wakeword' / 'hey_mirror.onnx')
    from backend.services.palm_detector import GestureSettings
    try:
        gesture = GestureSettings.from_env()
        from backend.services.mediapipe_gesture import HANDPOSE_FILENAME
        gesture_status = {'enabled': gesture.enabled, 'model_present': Path(gesture.model_path).is_file(),
                          'engine': 'mediapipe_onnx',
                          'landmark_model_present': Path(gesture.model_path).with_name(HANDPOSE_FILENAME).is_file(),
                          'runtime_importable': available('onnxruntime') and available('cv2')}
    except ValueError:
        gesture_status = {'configuration_valid': False}
    result = {'python': sys.version.split()[0],
              'core_importable': {name: available(name) for name in core},
              'optional_importable': {name: available(name) for name in hardware},
              'photo_gesture': gesture_status,
              'tools': {name: bool(shutil.which(name)) for name in ('ffmpeg', 'ffprobe', 'mpv', 'mpg123', 'wpctl', 'pactl', 'parec', 'xset')},
              'models': {'wakeword': wake_model.is_file(),
                         'stt_tokens': (stt_models/'tokens.txt').is_file(),
                         **{f'stt_{part}': bool(list(stt_models.glob(part+'*.onnx'))) for part in ('encoder', 'decoder', 'joiner')}}}
    result['dashboard'] = {'enabled': bool(os.getenv('DASHBOARD_SERVER_URL', '').strip())}
    result['photo_sharing'] = {'mode': os.getenv('PHOTO_SHARE_MODE', 'local'), 'boto3_importable': available('boto3')}
    try:
        Settings.from_env(); mirror_timezone()
        result['configuration_valid'] = True
    except (ValueError, KeyError):
        result['configuration_valid'] = False
    result['core_ready'] = all(result['core_importable'].values()) and result['configuration_valid']
    if result['photo_sharing']['mode'] == 'r2' and not available('boto3'):
        result['core_ready'] = False
    return result

if __name__ == '__main__':
    result = inspect()
    print(json.dumps(result, indent=2))
    sys.exit(0 if result['core_ready'] else 1)
