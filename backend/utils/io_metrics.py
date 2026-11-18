"""Bounded per-lane I/O timings. Does not retain arguments, URLs or exceptions."""
from collections import OrderedDict, Counter, deque
from contextlib import contextmanager
from functools import wraps
import math
import threading
import time

class IOStats:
    def __init__(self):
        self.lock = threading.RLock()
        self.lanes = OrderedDict()

    @contextmanager
    def record(self, key):
        started = time.monotonic()
        error = None
        try:
            yield
        except BaseException as exc:
            error = type(exc).__name__
            raise
        finally:
            with self.lock:
                row = self.lanes.setdefault(key, {'calls': 0, 'errors': Counter(), 'ms': deque(maxlen=256)})
                row['calls'] += 1
                if error: row['errors'][error] += 1
                row['ms'].append((time.monotonic()-started)*1000)
                while len(self.lanes) > 64: self.lanes.popitem(last=False)

    def snapshot(self):
        with self.lock:
            result = {}
            for key, row in self.lanes.items():
                samples = sorted(row['ms'])
                result[key] = {'calls': row['calls'], 'errors': dict(row['errors']), 'samples': len(samples),
                               'p50_ms': round(samples[max(0, math.ceil(len(samples)*.5)-1)], 2),
                               'p95_ms': round(samples[max(0, math.ceil(len(samples)*.95)-1)], 2)}
            return result

stats = IOStats()

def timed_async(function):
    @wraps(function)
    async def wrapper(*args, **kwargs):
        with stats.record(kwargs.get('key', 'io')):
            return await function(*args, **kwargs)
    return wrapper

def timed_sync(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        with stats.record(kwargs.get('key', 'sync')):
            return function(*args, **kwargs)
    return wrapper
