"""Own application tasks and release resources, including partial startup."""
import asyncio
import time
from backend.utils.execution import run_blocking

class LifecycleMixin:
    def start_background_services(self):
        self._background_tasks = [asyncio.create_task(self._microphone_watchdog()),
                                  asyncio.create_task(self._cache_maintenance())]
        from backend.services.dashboard_agent import DashboardAgent, DashboardSettings
        settings = DashboardSettings.from_env()
        if settings:
            from backend.services.calendar_service import get_calendar_service
            self._dashboard_agent = DashboardAgent(self, settings, get_calendar_service())
            self._background_tasks.append(asyncio.create_task(self._dashboard_agent.run()))
        from backend.services.photo_sharing import r2_enabled, PhotoShareWorker
        if r2_enabled():
            self._photo_share_worker = PhotoShareWorker(self)
            self._background_tasks.append(asyncio.create_task(self._photo_share_worker.run()))

    async def _microphone_watchdog(self):
        backoff = 1
        next_probe = 0.0
        while not self._closing:
            await asyncio.sleep(backoff)
            if self._closing: return
            mic = self.mic
            if mic and mic.is_running and (not getattr(mic, 'stream', None) or not mic.stream.active or
                    time.time() - mic._last_callback_time > 5):
                try: await run_blocking(self.stop_real_mic, key='mic.lifecycle', timeout=2)
                except Exception: pass
            if not self.mic or not self.mic.is_running:
                try:
                    options = getattr(self, '_mic_options', {})
                    started = await run_blocking(self.start_real_mic, **options, key='mic.lifecycle', timeout=5)
                    backoff = 1 if started else min(30, backoff*2)
                except Exception:
                    backoff = min(30, backoff*2)
            else:
                backoff = 1
                mic = self.mic
                now = time.monotonic()
                if getattr(mic, 'preferred_source', '') and now >= next_probe:
                    next_probe = now + 4
                    try:
                        await run_blocking(
                            mic.refresh_source,
                            lambda: not self._closing and self.mic is mic and self.current_sub_state == 'idle',
                            key='mic.lifecycle', timeout=5,
                        )
                    except Exception as exc:
                        print(f'[Micro] Kiểm tra nguồn ưu tiên: {type(exc).__name__}')

    async def _cache_maintenance(self):
        from backend.services.maintenance import maintain
        while not self._closing:
            try:
                # Do not prune a cache while a stream owns a writer or HTTP download.
                stream = getattr(self, '_music_stream', None)
                if not stream or not stream.active_requests:
                    if stream: stream.maintenance = True
                    try:
                        await run_blocking(maintain, self, key='maintenance', timeout=10)
                    finally:
                        if stream: stream.maintenance = False
            except Exception:
                pass
            await asyncio.sleep(300)

    async def shutdown(self):
        if getattr(self, '_closing', False): return
        self._closing = True
        try:
            self._cancel_current_request()
        except Exception as exc:
            print(f'[Shutdown] Request cleanup: {type(exc).__name__}')
        if self.photo_mode_active:
            try:
                await asyncio.wait_for(self.cancel_photo_mode(speak=False), 3)
            except Exception as exc:
                print(f'[Shutdown] Photo cleanup: {type(exc).__name__}')
        listen = getattr(self, '_listen_timeout_task', None)
        if listen: listen.cancel()
        tasks = getattr(self, '_background_tasks', [])
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if hasattr(self, 'stop_music'):
            try:
                await self.stop_music()
            except OSError as exc:
                print(f'[Shutdown] Music cleanup: {type(exc).__name__}')
        for fn, key in ((self.stop_real_mic, 'mic.lifecycle'),
                        (getattr(self.tts, 'shutdown', None), 'tts.lifecycle'),
                        (getattr(self.camera, 'release', None), 'camera'),
                        (getattr(getattr(self, '_palm_detector', None), 'close', None), 'photo.gesture'),
                        (getattr(getattr(self, 'ai', None), 'close', None), 'ai.lifecycle'),
                        (getattr(getattr(self, 'stt_engine', None), 'close', None), 'stt.lifecycle'),
                        (getattr(self.display, 'turn_on', None), 'display')):
            if fn:
                try: await run_blocking(fn, key=key, timeout=2)
                except Exception: pass
        await self.stop_server()
