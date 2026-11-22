"""Photo sessions, capture payloads, QR images and camera vision.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import tempfile
from uuid import uuid4
from backend.controllers.request_session import current_request
from backend.services.photo_session import PhotoSession
from backend.services.photo_gesture import PhotoGestureMixin
from backend.transport.protocol import decode_image
from backend.utils.dates import local_now
from backend.utils.execution import run_blocking, current_deadline, setting
import os

from backend.hardware.camera_service import SCREENSHOT_DIR


class PhotoServiceMixin(PhotoGestureMixin):
    """Photo sessions, capture payloads, QR images and camera vision."""

    def photo_base_url(self):
        access = getattr(self, 'access', None)
        host = access.settings.http_host if access and access.settings.http_host in ('127.0.0.1', 'localhost', '::1') else self.lan_ip
        if ':' in host: host = '[' + host + ']'
        return os.getenv('PHOTO_PUBLIC_BASE_URL', f'http://{host}:{self.http_port}').rstrip('/')

    def _build_photo_payload(self, filename: str, image_url: str) -> dict:
        from backend.transport.access import AccessPolicy
        access = getattr(self, 'access', None)
        if access is None:
            self.access = access = AccessPolicy()
        base = self.photo_base_url()
        signed = access.link('/view/' + filename, 'photo', filename)
        query = signed.split('?', 1)[1]
        return {'action': 'PHOTO_CAPTURED', 'image_url': image_url, 'filename': filename,
                'photo_url': base + signed, 'raw_photo_url': base + '/photo/' + filename + '?' + query,
                'qr_url': base + '/qr/' + filename + '?' + query,
                'lan_ip': self.lan_ip, 'http_port': self.http_port}

    async def _publish_vision(self, result, image_url=None):
        self._ensure_current_request()
        if not isinstance(result, dict):
            result = {}
        detections = result.get('detections')
        if not isinstance(detections, list):
            detections = []
        detections = [{'label': item['label']} for item in detections
                      if isinstance(item, dict) and isinstance(item.get('label'), str) and item['label'].strip()]
        status = result.get('status', 'available' if detections else 'unavailable')
        if status not in ('available', 'empty', 'unavailable'):
            status = 'unavailable'
        if status == 'unavailable':
            detections = []
        elif not detections:
            status = 'empty'
        summary = result.get('summary') or ('Không nhận diện được vật thể.' if status != 'available' else 'Đã phân tích hình ảnh.')
        await self.broadcast({'action': 'VISION_RESULT', 'status': status, 'source': result.get('source', 'gemini_vision'),
                              'observed_at': result.get('observed_at', local_now().isoformat()),
                              'detections': detections, 'summary': summary, 'image_url': image_url})
        await self._speak_response(summary)

    async def analyze_client_vision(self, data_url):
        fd, filepath = tempfile.mkstemp(prefix='vision-', suffix='.jpg', dir=SCREENSHOT_DIR)
        os.close(fd)
        try:
            def save_vision():
                content = decode_image(data_url)
                # r+b never recreates a file already removed by cancellation cleanup.
                with open(filepath, 'r+b') as file: file.write(content)
            await run_blocking(save_vision, key='photo.disk', timeout=6)
            if self.ai and self.ai.is_api_active():
                result = await asyncio.wait_for(self.ai.analyze_vision_with_gemini(filepath), timeout=20)
            else:
                result = {'status': 'unavailable', 'summary': 'Chưa kết nối được dịch vụ nhận diện hình ảnh.'}
            await self._publish_vision(result, data_url)
        except asyncio.CancelledError:
            raise
        except Exception:
            await self._publish_vision({'status': 'unavailable', 'summary': 'Không thể nhận diện hình ảnh lúc này.'})
        finally:
            try:
                os.unlink(filepath)
            except OSError:
                pass

    async def search_camera_vision(self, backend_fallback=False):
        self._ensure_current_request()
        request = self._request
        if not backend_fallback and self.clients:
            if request:
                request.vision_fallback_used = False
            await self.broadcast({'action': 'SEARCH', 'target': 'camera'})
            return
        if request and getattr(request, 'vision_fallback_used', False):
            return
        if request:
            request.vision_fallback_used = True
        try:
            if not self.camera:
                raise RuntimeError('Camera unavailable')
            capture = await run_blocking(self.camera.capture_photo, 'vision', save=False, key='camera', timeout=8)
            self._ensure_current_request()
            if not capture.get('success') or not capture.get('data_url'):
                raise RuntimeError('Capture failed')
            await self.analyze_client_vision(capture['data_url'])
        except asyncio.CancelledError:
            raise
        except Exception:
            await self._publish_vision({'status': 'unavailable',
                                       'summary': 'Không thể chụp hoặc nhận diện hình ảnh bằng camera tại gương.'})

    def _photo_current(self, session):
        return getattr(self, '_photo_session', None) is session and not session.cancelled.is_set()

    async def _photo_state(self, session, state):
        if not self._photo_current(session):
            return False
        session.state = state
        session.reset_gesture()
        self.photo_mode_active = state not in ('completed', 'failed', 'cancelled')
        await self.broadcast({'action': 'PHOTO_STATE', 'photo_session_id': session.session_id,
                              'owner_client_id': session.owner_id, 'photo_state': state})
        return True

    def _finish_photo_resources(self, session):
        session.reset_gesture()
        if session.timeout_task and session.timeout_task is not asyncio.current_task():
            session.timeout_task.cancel()
        if getattr(self, '_photo_session', None) is not session:
            return
        self._photo_timeout_task = None
        if self.mic and hasattr(self.mic, 'stop_photo_mode'):
            self.mic.stop_photo_mode()

    async def _photo_failed(self, session, message):
        if not self._photo_current(session):
            return
        await self._photo_state(session, 'failed')
        with session.lock:
            session.cancelled.set()
            if session.filename:
                try: os.unlink(os.path.join(SCREENSHOT_DIR, session.filename))
                except FileNotFoundError: pass
        self._finish_photo_resources(session)
        await self.broadcast({'action': 'PHOTO_FAILED', 'photo_session_id': session.session_id,
                              'photo_state': 'failed', 'response_text': message})

    def photo_snapshot(self):
        session = getattr(self, '_photo_session', None)
        if not session:
            return None
        result = {'photo_session_id': session.session_id, 'photo_state': session.state,
                  'owner_client_id': session.owner_id}
        if session.state == 'completed' and session.filename:
            payload = self._build_photo_payload(session.filename, '')
            payload['image_url'] = payload['raw_photo_url']
            from backend.services.photo_sharing import r2_enabled
            if r2_enabled():
                payload.update(session.share_result or {'photo_url': None, 'qr_url': None, 'share_status': 'uploading'})
            result['result'] = payload
        return result

    async def open_photo_preview(self):
        self._ensure_current_request()
        if self.photo_mode_active:
            await self.cancel_photo_mode(speak=False)
        ids = getattr(self, '_client_ids', {})
        owner = next((ids[client] for client in ids if client in self.clients), None)
        session = PhotoSession(owner_id=owner, capture_source='frontend' if owner else 'backend')
        self._photo_session = session
        self.photo_mode_active = True
        self.current_state = 1
        if self.mic and hasattr(self.mic, 'start_photo_mode'):
            self.mic.start_photo_mode(timeout_sec=60.)
        await self.broadcast({'action': 'OPEN_PHOTO_PREVIEW', 'photo_session_id': session.session_id,
                              'owner_client_id': owner, 'photo_state': 'opening',
                              'gesture': session.gesture_settings.public(),
                              'response_text': 'Đang mở camera. Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát.'})
        if not self._photo_current(session):
            return
        if owner is None:
            await self._photo_state(session, 'previewing')
        if not self._photo_current(session):
            return
        if self.tts:
            await self._speak_response('Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát.')
        if not self._photo_current(session):
            return

        async def timeout():
            token = current_request.set(None)
            timing = current_deadline.set(None)
            try:
                await asyncio.sleep(setting('PHOTO_TIMEOUT', 60))
                if self._photo_current(session) and self.photo_mode_active:
                    await self.cancel_photo_mode(timeout=True)
            except asyncio.CancelledError:
                pass
            finally:
                current_deadline.reset(timing)
                current_request.reset(token)
        session.timeout_task = asyncio.create_task(timeout())
        self._photo_timeout_task = session.timeout_task

    def _accept_photo_message(self, data, client_id):
        session = getattr(self, '_photo_session', None)
        if not session or not self._photo_current(session) or not self.photo_mode_active:
            return None
        if data.get('photo_session_id') != session.session_id or client_id != session.owner_id:
            return None
        return session

    async def handle_photo_message(self, data, client_id):
        session = self._accept_photo_message(data, client_id)
        if not session:
            return
        action = data.get('action')
        if action == 'PHOTO_PREVIEW_READY' and session.state == 'opening':
            session.capture_source = 'frontend' if data.get('success') is True else 'backend'
            await self._photo_state(session, 'previewing')
        elif action == 'PHOTO_CAPTURE_STARTED' and session.state == 'counting_down':
            await self._photo_state(session, 'capturing')
        elif action == 'CLIENT_PHOTO_CAPTURED' and session.state == 'capturing':
            await self._save_client_photo(session, data.get('data_url'))
        elif action == 'TRIGGER_BACKEND_CAPTURE' and session.state in ('counting_down', 'capturing'):
            await self._capture_backend_photo(session)
        elif action == 'CANCEL_PHOTO':
            await self.cancel_photo_mode(speak=False)

    async def start_photo_countdown(self, countdown=3):
        session = getattr(self, '_photo_session', None)
        if not session or not self._photo_current(session) or session.state != 'previewing':
            return
        countdown = max(1, min(10, int(countdown)))
        await self._photo_state(session, 'counting_down')
        if not self._photo_current(session):
            return
        await self.broadcast({'action': 'START_PHOTO_COUNTDOWN', 'countdown': countdown,
                              'photo_session_id': session.session_id, 'owner_client_id': session.owner_id})
        if session.owner_id is None:
            async def capture():
                token = current_request.set(None)
                timing = current_deadline.set(session.deadline)
                try:
                    await asyncio.sleep(countdown)
                    await self._capture_backend_photo(session)
                except asyncio.CancelledError:
                    pass
                finally:
                    current_deadline.reset(timing)
                    current_request.reset(token)
            session.task = asyncio.create_task(capture())

    async def _capture_backend_photo(self, session):
        if not self._photo_current(session) or session.state not in ('counting_down', 'capturing'):
            return
        session.task = asyncio.current_task()
        await self._photo_state(session, 'capturing')
        try:
            if not self.camera:
                raise RuntimeError('Camera unavailable')
            result = await run_blocking(self.camera.capture_photo, 'photo', save=False, key='camera', timeout=8)
            if not self._photo_current(session):
                return
            if not result.get('success') or not result.get('data_url'):
                raise RuntimeError('Capture failed')
            # Re-save into a session-specific file and wait for acknowledgement.
            await self._save_client_photo(session, result['data_url'])
        except asyncio.CancelledError:
            raise
        except Exception:
            await self._photo_failed(session, 'Không thể chụp và lưu ảnh bằng camera tại gương.')

    async def _save_client_photo(self, session, data_url):
        if not self._photo_current(session) or session.state != 'capturing':
            return
        session.task = asyncio.current_task()
        await self._photo_state(session, 'saving')
        filename = f'photo_{session.session_id}.jpg'
        session.filename = filename
        filepath = os.path.join(SCREENSHOT_DIR, filename)
        def save():
            if not isinstance(data_url, str) or not data_url.startswith('data:image/jpeg;base64,'):
                raise ValueError('Expected JPEG data URL')
            content = decode_image(data_url)
            import shutil
            if shutil.disk_usage(SCREENSHOT_DIR).free < int(os.getenv('PHOTO_MIN_FREE_MB', '128')) * 1024**2:
                raise OSError('Insufficient free space for photo')
            if not content:
                raise ValueError('Empty photo')
            fd, temporary = tempfile.mkstemp(prefix='photo-', suffix='.tmp', dir=SCREENSHOT_DIR)
            try:
                with os.fdopen(fd, 'wb') as file:
                    file.write(content)
                with session.lock:
                    if session.cancelled.is_set():
                        return
                    os.replace(temporary, filepath)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        try:
            await run_blocking(save, key='photo.disk', timeout=setting('PHOTO_SAVE_TIMEOUT', 6))
            if not self._photo_current(session):
                return
            payload = self._build_photo_payload(filename, data_url)
            from backend.services.photo_sharing import r2_enabled
            if r2_enabled():
                payload.update(photo_url=None, qr_url=None, share_status='uploading')
                session.share_result = {'photo_url': None, 'qr_url': None, 'share_status': 'uploading'}
            await self._photo_state(session, 'completed')
            self._finish_photo_resources(session)
            await self.broadcast({**payload, 'photo_session_id': session.session_id,
                                  'photo_state': 'completed', 'status': 'available'})
            if r2_enabled():
                worker = getattr(self, '_photo_share_worker', None)
                if not worker or not worker.enqueue(session, filepath):
                    session.share_result = {'photo_url': None, 'qr_url': None, 'share_status': 'failed'}
                    await self.broadcast({'action': 'PHOTO_SHARE_READY', 'photo_session_id': session.session_id,
                                          **session.share_result})
        except asyncio.CancelledError:
            raise
        except Exception:
            await self._photo_failed(session, 'Không lưu được ảnh. Chưa có ảnh được xác nhận thành công.')

    async def cancel_photo_mode(self, timeout=False, speak=True):
        session = getattr(self, '_photo_session', None)
        if not session or session.state in ('completed', 'failed', 'cancelled'):
            return
        with session.lock:
            session.cancelled.set()
            session.state = 'cancelled'
            if session.filename:
                try:
                    os.unlink(os.path.join(SCREENSHOT_DIR, session.filename))
                except OSError:
                    print('[Photo] Could not remove cancelled file')
        self.photo_mode_active = False
        if session.task and session.task is not asyncio.current_task():
            session.task.cancel()
        self._finish_photo_resources(session)
        text = 'Đã tự động hủy chụp ảnh do hết thời gian chờ.' if timeout else 'Đã hủy chụp ảnh.'
        await self.broadcast({'action': 'CANCEL_PHOTO', 'photo_session_id': session.session_id,
                              'photo_state': 'cancelled', 'text': text})
        if self.tts:
            self.tts.stop()
        if speak:
            await self._speak_response(text)

    async def take_photo(self, countdown=3, preview_url=None):
        await self.open_photo_preview()
