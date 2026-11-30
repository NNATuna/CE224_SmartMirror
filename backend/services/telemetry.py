"""Bounded, content-free request timings and capability snapshots."""
from collections import OrderedDict, Counter
import math
import threading
import time

class Metrics:
    def __init__(self, capacity=256):
        self.capacity = capacity
        self.requests = OrderedDict()
        self.errors = Counter()
        self.lock = threading.RLock()

    def mark(self, request_id, stage, error=None, timestamp=None):
        if not request_id: return
        with self.lock:
            row = self.requests.setdefault(request_id, {})
            row.setdefault(stage, time.monotonic() if timestamp is None else timestamp)
            if error: self.errors[str(error)[:80]] += 1
            while len(self.requests) > self.capacity: self.requests.popitem(last=False)

    def summary(self):
        with self.lock:
            values, voice, endpoint = {}, {}, {}
            for row in self.requests.values():
                if 'request_start' not in row: continue
                for stage, stamp in row.items():
                    if stage != 'request_start': values.setdefault(stage, []).append((stamp-row['request_start'])*1000)
                if 'voice_start' in row:
                    for stage, stamp in row.items():
                        if stage not in ('voice_start',):
                            voice.setdefault(stage, []).append((stamp-row['voice_start'])*1000)
                if 'endpoint' in row and 'tts_player_started' in row:
                    endpoint.setdefault('tts_player_started', []).append((row['tts_player_started'] - row['endpoint']) * 1000)
            values.pop('voice_start', None)
            values.pop('endpoint', None)
            def quantile(items, q):
                ordered = sorted(items)
                return round(ordered[max(0, math.ceil(len(items)*q)-1)], 2)
            def summarize(stages):
                return {stage: {'count': len(items), 'p50': quantile(items, .5), 'p95': quantile(items, .95)}
                        for stage, items in stages.items()}

            return {'requests_retained': len(self.requests), 'errors': dict(self.errors),
                    'milliseconds_from_request_start': summarize(values),
                    'milliseconds_from_wakeword': summarize(voice),
                    'milliseconds_from_speech_endpoint': summarize(endpoint)}

    @staticmethod
    def capabilities(backend):
        mic, tts, ai = getattr(backend, 'mic', None), getattr(backend, 'tts', None), getattr(backend, 'ai', None)
        return {'microphone_open': bool(mic and mic.is_running),
                'microphone_dropped_frames': getattr(mic, 'dropped_frames', 0) if mic else 0,
                'microphone_driver_overflows': getattr(mic, 'driver_overflows', 0) if mic else 0,
                'tts_player_available': bool(tts and tts.is_enabled and tts.player_cmd),
                'ai_configured': bool(ai and ai.is_api_active()),
                'local_stt_loaded': bool(getattr(getattr(getattr(backend, 'stt_engine', None), 'local_stt', None), 'is_ready', False)),
                'wakeword_loaded': bool(getattr(getattr(mic, 'wakeword_detector', None), 'is_ready', False)),
                'camera_constructed': bool(getattr(backend, 'camera', None)),
                'smart_home_mode': __import__('os').getenv('SMART_HOME_MODE', 'simulated')}
