"""Offline installation checks. Never opens a device or calls a provider."""
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from backend.config import ROOT, Settings
from backend.utils.dates import mirror_timezone

def inspect():
    core = ('websockets', 'aiohttp', 'dotenv', 'google.genai', 'numpy', 'requests',
            'speech_recognition', 'yt_dlp', 'icalendar', 'recurring_ical_events', 'gtts', 'PIL', 'qrcode')
    hardware = ('sounddevice', 'cv2', 'scipy', 'onnxruntime', 'openwakeword', 'sherpa_onnx')
    def available(name):
        try: return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError): return False
    import os
    models = ROOT / 'models'
    stt_models = Path(os.getenv('STT_MODEL_DIR', str(models/'stt')))
    wake_model = Path(os.getenv('WAKEWORD_MODEL_PATH', str(models/'wakeword'/'hey_mirror.onnx')))
    result = {'python': sys.version.split()[0],
              'core_importable': {name: available(name) for name in core},
              'optional_importable': {name: available(name) for name in hardware},
              'tools': {name: bool(shutil.which(name)) for name in ('ffmpeg', 'ffprobe', 'mpv', 'mpg123', 'wpctl', 'pactl', 'xset')},
              'models': {'wakeword': wake_model.is_file(),
                         'stt_tokens': (stt_models/'tokens.txt').is_file(),
                         **{f'stt_{part}': bool(list(stt_models.glob(part+'*.onnx'))) for part in ('encoder', 'decoder', 'joiner')}}}
    try:
        Settings.from_env(); mirror_timezone()
        result['configuration_valid'] = True
    except (ValueError, KeyError):
        result['configuration_valid'] = False
    result['core_ready'] = all(result['core_importable'].values()) and result['configuration_valid']
    return result

if __name__ == '__main__':
    result = inspect()
    print(json.dumps(result, indent=2))
    sys.exit(0 if result['core_ready'] else 1)
