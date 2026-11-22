"""Photo-only inference using mirrored preview frames supplied by its owner."""
import asyncio
import time
from backend.services.palm_detector import create_palm_detector as PalmDetector
from backend.utils.execution import run_blocking


class PhotoGestureMixin:
    async def _send_gesture_result(self, session, data, **result):
        payload = {'version': 1, 'action': 'PHOTO_GESTURE_RESULT',
                   'photo_session_id': session.session_id, 'frame_id': data['frame_id'], **result}
        for client, client_id in getattr(self, '_client_ids', {}).items():
            if client_id == session.owner_id:
                outbox = getattr(self, '_outboxes', {}).get(client)
                if outbox:
                    # No conversational request_id/ACK/log spam for preview telemetry.
                    outbox.offer(payload)
                    return
        # Also supports offline tests and legacy adapters without an outbox.
        await self.broadcast(payload)

    async def handle_photo_gesture(self, data, client_id):
        session = self._accept_photo_message(data, client_id)
        if not session:
            return
        settings = session.gesture_settings
        if (not settings.enabled or session.gesture_unavailable or session.capture_source != 'frontend'
                or session.state not in ('previewing', 'counting_down')):
            await self._send_gesture_result(session, data, status='inactive')
            return
        frame_id = data['frame_id']
        now = time.monotonic()
        if (session.gesture_busy or frame_id <= session.gesture_frame_id
                or now - session.gesture_last_received < settings.interval_ms / 1000 * 0.8):
            session.reset_gesture()
            await self._send_gesture_result(session, data, status='reset')
            return
        session.gesture_frame_id = frame_id
        session.gesture_last_received = now
        state = session.state
        session.gesture_busy = True
        try:
            detector = getattr(self, '_palm_detector', None)
            if detector is None or detector.settings != settings:
                detector = self._palm_detector = PalmDetector(settings)
            detection = await run_blocking(detector.detect, data['data_url'],
                                           key='photo.gesture', timeout=2)
            if not self._photo_current(session):
                return
            if session.state != state or time.monotonic() - now > settings.max_gap:
                session.reset_gesture()
                await self._send_gesture_result(session, data, status='reset')
                return
            tracked = session.gesture_tracker.update(detection, now, settings, data['view_id'])
            # A dropped/unstable box resets confirmation immediately; no stale
            # box is retained and no time is accumulated during reacquisition.
            control = dict(tracked, box=tracked['raw_box']) if tracked else None
            region, progress, confirmed = session.gesture_hold.update(
                control, now, settings, data['view_id'], allow_capture=state == 'previewing')
            if settings.debug:
                print(f'[Photo gesture tracking] frame={frame_id} {session.gesture_tracker.reason} '
                      f'region={region} progress={progress:.3f}')
            await self._send_gesture_result(session, data, status='available', detection=tracked,
                                            region=region, progress=progress,
                                            remaining=max(0, settings.hold_seconds * (1 - progress)))
            # Sending can yield: voice cancellation/capture may have changed the session.
            if confirmed and self._photo_current(session) and session.state == state:
                session.reset_gesture()
                if region == 'cancel':
                    await self.cancel_photo_mode(speak=False)
                elif region == 'capture':
                    if self.tts:
                        self.tts.stop()
                    await self.start_photo_countdown(countdown=settings.countdown)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            session.reset_gesture()
            if self._photo_current(session):
                session.gesture_unavailable = True
                print(f'[Photo gesture] Unavailable: {type(exc).__name__}: {exc}')
                await self._send_gesture_result(session, data, status='unavailable')
        finally:
            session.gesture_busy = False
