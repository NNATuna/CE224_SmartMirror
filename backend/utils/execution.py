"""Deadlines and bounded blocking I/O. Late SDK results never enter the caller."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
import math
import os
import queue
import threading
import time
from backend.utils.io_metrics import timed_async, timed_sync


class WorkTimeout(TimeoutError):
    pass


class WorkCancelled(WorkTimeout):
    pass


class ServiceBusy(RuntimeError):
    pass


def setting(name, default):
    try:
        value = float(os.getenv(name, str(default)))
        return value if math.isfinite(value) and value > 0 else default
    except ValueError:
        return default


class Deadline:
    def __init__(self, seconds, parent=None):
        self.end = time.monotonic() + seconds
        if parent:
            self.end = min(self.end, parent.end)

    def remaining(self, cap=None):
        value = self.end - time.monotonic()
        if value <= 0:
            raise WorkTimeout('operation deadline exceeded')
        return min(value, cap) if cap is not None else value


current_deadline = ContextVar('mirror_deadline', default=None)


def remaining(cap=5.):
    deadline = current_deadline.get()
    return deadline.remaining(cap) if deadline else cap


def check_budget():
    from backend.controllers.request_session import current_request
    request = current_request.get()
    if request and request.cancelled.is_set():
        raise WorkCancelled('request cancelled')
    remaining()


@contextmanager
def budget(seconds):
    deadline = Deadline(seconds, current_deadline.get())
    token = current_deadline.set(deadline)
    try:
        yield deadline
    finally:
        current_deadline.reset(token)


class Circuit:
    def __init__(self, threshold=3, cooldown=30.):
        self.threshold, self.cooldown = threshold, cooldown
        self._entries = {}
        self._lock = threading.Lock()

    def allow(self, key):
        with self._lock:
            failures, until = self._entries.get(key, (0, 0))
            return time.monotonic() >= until

    def fail(self, key):
        with self._lock:
            failures, _ = self._entries.get(key, (0, 0))
            failures += 1
            self._entries[key] = (failures, time.monotonic() + self.cooldown if failures >= self.threshold else 0)

    def success(self, key):
        with self._lock:
            self._entries.pop(key, None)


circuit = Circuit()
_slots = {}
_slots_lock = threading.Lock()


def _launch(function, args, kwargs, key, timeout, complete):
    """No executor queue: at most two unfinished calls in each named lane."""
    with _slots_lock:
        slots = _slots.setdefault(key, threading.BoundedSemaphore(2))
    if not slots.acquire(blocking=False):
        raise ServiceBusy(key)
    context = copy_context()
    def work():
        try:
            def invoke():
                with budget(timeout):
                    check_budget()
                    result = function(*args, **kwargs)
                    check_budget()
                    return result
            complete(True, context.run(invoke))
        except BaseException as exc:
            complete(False, exc)
        finally:
            slots.release()
    threading.Thread(target=work, name='mirror-' + key, daemon=True).start()


@timed_async
async def run_blocking(function, *args, key='io', timeout=5., breaker=False, **kwargs):
    check_budget()
    timeout = remaining(timeout)
    if breaker and not circuit.allow(key):
        raise ServiceBusy('provider cooling down')
    loop = asyncio.get_running_loop()
    result = loop.create_future()
    def complete(ok, value):
        def deliver():
            if not result.done():
                if ok:
                    result.set_result(value)
                else:
                    result.set_exception(value if isinstance(value, Exception) else RuntimeError(type(value).__name__))
        if not loop.is_closed():
            try:
                loop.call_soon_threadsafe(deliver)
            except RuntimeError:
                pass
    _launch(function, args, kwargs, key, timeout, complete)
    try:
        done, _ = await asyncio.wait({result}, timeout=timeout)
        if not done:
            raise WorkTimeout(key)
        value = result.result()
        check_budget()
        if breaker:
            circuit.success(key)
        return value
    except (ServiceBusy, WorkCancelled):
        raise
    except asyncio.CancelledError:
        raise
    except Exception:
        if breaker:
            circuit.fail(key)
        raise
    finally:
        if not result.done():
            result.cancel()
        elif not result.cancelled():
            result.exception()


@timed_sync
def call_sync(function, *args, key='sync', timeout=5., breaker=False, **kwargs):
    check_budget()
    timeout = remaining(timeout)
    if breaker and not circuit.allow(key):
        raise ServiceBusy('provider cooling down')
    result = queue.Queue(maxsize=1)
    _launch(function, args, kwargs, key, timeout, lambda ok, value: result.put((ok, value)))
    try:
        try:
            ok, value = result.get(timeout=timeout)
        except queue.Empty:
            raise WorkTimeout(key) from None
        check_budget()
        if not ok:
            raise value
        if breaker:
            circuit.success(key)
        return value
    except (ServiceBusy, WorkCancelled):
        raise
    except Exception:
        if breaker:
            circuit.fail(key)
        raise


def retryable(error):
    code = getattr(error, 'code', None) or getattr(error, 'status_code', None) or getattr(getattr(error, 'response', None), 'status_code', None)
    return code not in (400, 401, 403, 404) and not isinstance(error, (WorkTimeout, ServiceBusy))


def sdk_http_options(cap=5., *, server_timeout=None):
    from google.genai import types
    timeout_ms = max(1, int(remaining(cap) * 1000))
    # Gemini requires a server deadline of at least 10 seconds. Keep the
    # transport timeout within the caller's budget. A stream can have a
    # longer overall server deadline than the timeout between reads.
    server_seconds = timeout_ms / 1000 if server_timeout is None else server_timeout
    return types.HttpOptions(timeout=timeout_ms,
                             headers={'X-Server-Timeout': str(max(10, math.ceil(server_seconds)))},
                             retry_options=types.HttpRetryOptions(attempts=1))
