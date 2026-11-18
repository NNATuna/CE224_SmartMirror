"""Bounded control queue; amplitude is replaceable telemetry."""
import asyncio
import json

class Outbox:
    def __init__(self, socket, timeout=1, capacity=64):
        self.socket, self.timeout = socket, timeout
        self.queue = asyncio.Queue(capacity)
        self.amplitude = None
        self.ready = asyncio.Event()
        self.task = asyncio.create_task(self.run())
        self.closed = False

    def offer(self, payload):
        if self.closed:
            return False
        if payload.get('type') == 'amplitude':
            self.amplitude = payload
        else:
            try:
                self.queue.put_nowait(payload)
            except asyncio.QueueFull:
                # Do not silently drop controls; reconnect obtains a fresh snapshot.
                self.closed = True
                self.ready.set()
                return False
        self.ready.set()
        return True

    async def run(self):
        try:
            while not self.closed:
                await self.ready.wait()
                while not self.queue.empty() or self.amplitude is not None:
                    if self.closed:
                        break
                    if not self.queue.empty():
                        payload = self.queue.get_nowait()
                    else:
                        payload, self.amplitude = self.amplitude, None
                    await asyncio.wait_for(self.socket.send(json.dumps(payload, ensure_ascii=False)), self.timeout)
                self.ready.clear()
        except (Exception, asyncio.CancelledError):
            pass
        finally:
            self.closed = True
            try:
                await asyncio.wait_for(self.socket.close(code=1013, reason='Reconnect for current state'), self.timeout)
            except Exception:
                pass

    async def close(self):
        self.closed = True
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
