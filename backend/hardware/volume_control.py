"""System sink volume; confirmation follows an actual mixer readback."""
import math
from backend.utils.execution import check_budget, remaining
import os
import re
import shutil
import subprocess
import threading


class VolumeControl:
    def __init__(self):
        self._lock = threading.Lock()

    @staticmethod
    def _run(args):
        check_budget()
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=remaining(2), env={**os.environ, 'LC_ALL': 'C'}).stdout

    def change(self, *, volume=None, delta=None):
        if (volume is None) == (delta is None):
            return {'success': False, 'error': 'invalid_volume'}
        value = volume if volume is not None else delta
        if type(value) not in (int, float) or not math.isfinite(value) or not -1 <= value <= 1 or (volume is not None and volume < 0):
            return {'success': False, 'error': 'invalid_volume'}
        with self._lock:
            try:
                if shutil.which('wpctl'):
                    tool, target = 'wpctl', '@DEFAULT_AUDIO_SINK@'
                    state = {}
                    def read():
                        output = self._run([tool, 'get-volume', target])
                        state['muted'] = '[MUTED]' in output
                        match = re.search(r'Volume:\s*([\d.]+)', output)
                        if not match: raise ValueError('invalid mixer output')
                        return float(match.group(1))
                    current = read()
                    requested = max(0., min(1., volume if volume is not None else current + delta))
                    self._run([tool, 'set-volume', target, str(requested)])
                    self._run([tool, 'set-mute', target, '0'])
                    actual = read()
                    if state['muted']:
                        raise ValueError('Sink remains muted')
                elif shutil.which('pactl'):
                    target = '@DEFAULT_SINK@'
                    def read():
                        percentages = re.findall(r'(\d+)%', self._run(['pactl', 'get-sink-volume', target]))
                        if not percentages: raise ValueError('invalid mixer output')
                        return sum(map(int, percentages)) / (100 * len(percentages))
                    current = read()
                    requested = max(0., min(1., volume if volume is not None else current + delta))
                    self._run(['pactl', 'set-sink-volume', target, f'{round(requested * 100)}%'])
                    self._run(['pactl', 'set-sink-mute', target, '0'])
                    actual = read()
                    if self._run(['pactl', 'get-sink-mute', target]).strip().lower() != 'mute: no':
                        raise ValueError('Mute state not confirmed')
                else:
                    return {'success': False, 'error': 'mixer_unavailable', 'scope': 'system_local'}
                if abs(actual - requested) > 0.025:
                    return {'success': False, 'error': 'volume_not_confirmed', 'scope': 'system_local'}
                return {'success': True, 'volume': actual, 'scope': 'system_local'}
            except (OSError, subprocess.SubprocessError, ValueError):
                return {'success': False, 'error': 'mixer_failed', 'scope': 'system_local'}
