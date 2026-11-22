"""WebSocket connections, broadcasts and server lifecycle.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
from uuid import uuid4
import json

import websockets

from backend.controllers.request_session import RequestSession, current_request
from backend.utils.execution import current_deadline, setting
from backend.transport.protocol import VERSION, ProtocolError, validate_command, RateLimit, PHOTO_ACTIONS
from backend.transport.outbox import Outbox


class WebSocketServerMixin:
    """WebSocket connections, broadcasts and server lifecycle."""

    def snapshot(self, client_id=None):
        request = getattr(self, '_request', None)
        return {'version': VERSION, 'seq': getattr(self, '_sequence', 0), 'snapshot': True,
                'state': self.current_state, 'subState': self.current_sub_state,
                'request_id': request.request_id if request else None,
                'speech_id': self._speech_id, 'client_id': client_id,
                'photo': self.photo_snapshot() if hasattr(self, 'photo_snapshot') else None,
                'job': {'request_id': request.request_id, 'cancelled': request.cancelled.is_set(),
                        'presentation': dict(request.presentation) if not request.cancelled.is_set() else None} if request else None,
                'media': getattr(self, '_media_playback', None),
                'smart_home': getattr(self, '_smart_home', None),
                'calendar': getattr(self, '_dashboard_calendar', None)}

    async def _accept_connection(self, websocket):
        pending = getattr(self, '_auth_pending', 0)
        if len(self.clients) + pending >= self.access.settings.max_clients:
            await websocket.close(code=1013, reason='Connection limit')
            return
        self._auth_pending = pending + 1
        try:
            accepted = await self._authorize_connection(websocket)
        finally:
            self._auth_pending -= 1
        if accepted:
            await self._handle_connection(websocket)

    async def _authorize_connection(self, websocket):
        if getattr(self, '_closing', False):
            await websocket.close(code=1013, reason='Shutting down')
            return
        access = self.access
        peer = websocket.remote_address[0] if websocket.remote_address else ''
        request = getattr(websocket, 'request', None)
        headers = request.headers if request else getattr(websocket, 'request_headers', {})
        origin = headers.get('Origin')
        if len(self.clients) >= access.settings.max_clients or (origin and origin not in access.settings.origins):
            await websocket.close(code=1008, reason='Access denied')
            return
        token = ''
        if access.settings.token:
            try:
                raw = await asyncio.wait_for(websocket.recv(), 3)
                if len(raw) > 1024:
                    raise ValueError()
                message = json.loads(raw)
                if message.get('action') != 'AUTH':
                    raise ValueError()
                token = message.get('token', '')
            except Exception:
                await websocket.close(code=1008, reason='Authentication required')
                return
        if not access.control(peer, origin, token):
            await websocket.close(code=1008, reason='Access denied')
            return
        # Authentication awaits; recheck the cap before admitting the client.
        if len(self.clients) >= access.settings.max_clients:
            await websocket.close(code=1013, reason='Connection limit')
            return
        return True

    async def _handle_connection(self, websocket):
        self.clients.add(websocket)
        if not hasattr(self, '_client_ids'):
            self._client_ids = {}
        client_id = uuid4().hex
        self._client_ids[websocket] = client_id
        pending = set()
        gesture_pending = set()
        limiter = RateLimit()
        gesture_limiter = RateLimit()  # Preview traffic must not consume the control budget.
        seen = {}
        if not hasattr(self, '_outboxes'):
            self._outboxes = {}
        outbox = Outbox(websocket, timeout=setting('WS_SEND_TIMEOUT', 1))
        self._outboxes[websocket] = outbox
        try:
            client_ip = websocket.remote_address[0] if websocket.remote_address else "unknown"
        except Exception:
            client_ip = "unknown"
        print(f"[+] MagicMirror đã kết nối thành công từ: {client_ip}")

        outbox.offer(self.snapshot(client_id))

        try:
            async for message in websocket:
                try:
                    try:
                        data = validate_command(json.loads(message))
                    except (ValueError, TypeError) as exc:
                        if not limiter.accept():
                            await websocket.close(code=1008, reason='Rate limit')
                            break
                        outbox.offer({'version': VERSION, 'action': 'PROTOCOL_ERROR',
                                      'reason': str(exc)[:80] if isinstance(exc, ProtocolError) else 'invalid_json'})
                        continue
                    active_limiter = gesture_limiter if data['action'] == 'PHOTO_GESTURE_FRAME' else limiter
                    if not active_limiter.accept():
                        await websocket.close(code=1008, reason='Rate limit')
                        break
                    message_id = data.get('message_id')
                    if message_id and message_id in seen:
                        outbox.offer({'version': VERSION, 'action': 'ACK', 'message_id': message_id,
                                      'status': 'duplicate', 'original_status': seen[message_id]})
                        continue
                    act = data.get("action") or data.get("type")
                    request = self._request
                    photo_message = act in PHOTO_ACTIONS or act in ('UI_APPLIED', 'MEDIA_PLAYBACK')
                    if not photo_message and data.get("request_id") and (request is None or
                            data["request_id"] != request.request_id):
                        continue
                    if not photo_message and request and request.cancelled.is_set() and act not in (
                            "STOP_SPEAKING", "INTERRUPT", "STOP_TTS"):
                        continue

                    if message_id:
                        seen[message_id] = 'accepted'
                        while len(seen) > 128: seen.pop(next(iter(seen)))

                    async def dispatch(message, session, photo_message=photo_message):
                        token = current_request.set(None if photo_message else session)
                        detached = message.get('action') in ('MEDIA_PLAYBACK', 'UI_APPLIED')
                        photo = getattr(self, '_photo_session', None)
                        timing = current_deadline.set(None if detached else (
                            photo.deadline if photo_message and photo else session.deadline if session else None))
                        try:
                            await self._handle_client_action(message, client_id=client_id)
                            if message.get('message_id'):
                                if message['message_id'] in seen: seen[message['message_id']] = 'handled'
                                outbox.offer({'version': VERSION, 'action': 'ACK',
                                              'message_id': message['message_id'], 'status': 'handled'})
                        except asyncio.CancelledError:
                            if message.get('message_id') in seen: seen[message['message_id']] = 'cancelled'
                        except Exception:
                            if message.get('message_id') in seen: seen[message['message_id']] = 'failed'
                            outbox.offer({'version': VERSION, 'action': 'COMMAND_ERROR',
                                          'message_id': message.get('message_id'), 'reason': 'handler_failed'})
                        finally:
                            current_deadline.reset(timing)
                            current_request.reset(token)

                    if act == 'PHOTO_GESTURE_FRAME':
                        # Inference cannot block control reception or reject an actual photo as busy.
                        if gesture_pending:
                            photo = self._accept_photo_message(data, client_id)
                            if photo:
                                photo.reset_gesture()
                            outbox.offer({'version': VERSION, 'action': 'PHOTO_GESTURE_RESULT',
                                          'photo_session_id': data['photo_session_id'],
                                          'frame_id': data['frame_id'], 'status': 'reset'})
                            continue
                        task = asyncio.create_task(dispatch(data, request))
                        gesture_pending.add(task)
                        task.add_done_callback(gesture_pending.discard)
                        task.add_done_callback(self._client_action_done)
                        await asyncio.sleep(0)
                    elif act in ("CLIENT_VISION_FRAME", "TRIGGER_BACKEND_VISION", "TRIGGER_BACKEND_CAPTURE", "CLIENT_PHOTO_CAPTURED"):
                        # Keep one camera/AI task per connection and receive interrupts.
                        if pending:
                            if message_id: seen[message_id] = 'busy'
                            outbox.offer({'version': VERSION, 'action': 'COMMAND_ERROR', 'message_id': message_id, 'reason': 'busy'})
                            continue
                        if request is None:
                            request = RequestSession()
                            self._request = request
                        task = asyncio.create_task(dispatch(data, request))
                        pending.add(task)
                        if request and not photo_message:
                            request.tasks.add(task)
                            task.add_done_callback(request.tasks.discard)
                        task.add_done_callback(pending.discard)
                        task.add_done_callback(self._client_action_done)
                        await asyncio.sleep(0)
                    else:
                        await dispatch(data, request)
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            pending.update(gesture_pending)
            for task in list(pending):
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            session = getattr(self, '_photo_session', None)
            if session and session.owner_id == client_id and self.photo_mode_active:
                try: await self.cancel_photo_mode(speak=False)
                except Exception as exc: print(f'[Photo] Disconnect cleanup: {type(exc).__name__}')
            if hasattr(self, 'handle_media_disconnect'):
                self.handle_media_disconnect(client_id)
            self._outboxes.pop(websocket, None)
            await outbox.close()
            self._client_ids.pop(websocket, None)
            self.clients.discard(websocket)
            print(f"[-] Client {client_ip} đã ngắt kết nối.")

    @staticmethod
    def _client_action_done(task):
        if not task.cancelled() and task.exception():
            print(f"[WebSocket] Client action failed: {task.exception()}")

    async def _handle_client_action(self, data, client_id=None):
        self._ensure_current_request()
        act = data.get('action') or data.get('type')
        if act == 'PING':
            return
        if act == 'UI_APPLIED':
            record = getattr(self, '_delivery_times', {}).get(data['seq'])
            if record and hasattr(self, 'metrics'):
                self.metrics.mark(record, 'ui_' + data.get('phase', 'feedback') + '_applied')
            return
        if act == 'MEDIA_PLAYBACK':
            await self.handle_media_playback(data, client_id)
        elif act == 'PHOTO_GESTURE_FRAME':
            await self.handle_photo_gesture(data, client_id)
        elif act in ('PHOTO_PREVIEW_READY', 'PHOTO_CAPTURE_STARTED', 'CLIENT_PHOTO_CAPTURED',
                   'TRIGGER_BACKEND_CAPTURE', 'CANCEL_PHOTO'):
            await self.handle_photo_message(data, client_id)
        elif act == 'TRIGGER_BACKEND_VISION':
            await self.search_camera_vision(backend_fallback=True)
        elif act == 'CLIENT_VISION_FRAME':
            await self.analyze_client_vision(data.get('data_url'))
        elif act in ('STOP_SPEAKING', 'INTERRUPT', 'STOP_TTS'):
            await self.stop_speaking()

    async def start_server(self):
        """Khởi động WebSocket Server và Photo HTTP Server bất đồng bộ"""
        self._loop = asyncio.get_running_loop()
        self.server = await websockets.serve(self._accept_connection, self.host, self.port,
            origins=[*self.access.settings.origins, None], max_size=self.access.settings.max_message,
            max_queue=4, compression=None, open_timeout=5, close_timeout=2)
        try:
            await self.start_photo_http_server()
        except BaseException:
            self.server.close()
            await self.server.wait_closed()
            raise
        print("==================================================================")
        print(f"[+] Python Mirror Backend Server đang chạy tại ws://{self.host}:{self.port}")
        print(f"[+] Photo QR Download Server đang chạy tại http://{self.lan_ip}:{self.http_port}")
        print("    Đang lắng nghe kết nối từ MagicMirror (MMM-StateControl)...")
        print("==================================================================")

    async def stop_server(self):
        """Đóng an toàn tất cả các máy chủ WebSocket và HTTP"""
        if self._http_runner:
            try:
                await asyncio.wait_for(self._http_runner.cleanup(), 5)
            except Exception:
                pass
        if self.server:
            try:
                self.server.close()
                await asyncio.wait_for(self.server.wait_closed(), 5)
            except Exception:
                pass

    async def broadcast(self, payload: dict):
        """Gửi gói tin JSON tới tất cả các màn hình gương đang kết nối"""
        self._ensure_current_request()
        request = current_request.get() or self._request
        payload = dict(payload)
        self._sequence = getattr(self, '_sequence', 0) + 1
        payload.setdefault('version', VERSION)
        payload.setdefault('seq', self._sequence)
        if request:
            payload.setdefault("request_id", request.request_id)
        is_amp = payload.get("type") == "amplitude"
        if request and not is_amp:
            if not hasattr(self, '_delivery_times'): self._delivery_times = {}
            self._delivery_times[self._sequence] = request.request_id
            while len(self._delivery_times) > 256: self._delivery_times.pop(next(iter(self._delivery_times)))
        act = payload.get("action") or payload.get("state")
        if not self.clients:
            if not is_amp:
                print(f"[⚠️ WebSocket] Chưa có màn hình MagicMirror nào kết nối (ws://0.0.0.0:{self.port}) để nhận '{act}'! (0 client)")
            return
        if not is_amp and act:
            print(f"[📡 WebSocket ➔ MagicMirror] Đã gửi lệnh '{act}' tới {len(self.clients)} màn hình gương.")
        message = json.dumps(payload, ensure_ascii=False)
        async def deliver(client):
            outboxes = getattr(self, '_outboxes', {})
            outbox = outboxes.get(client) if outboxes else None
            if outbox:
                outbox.offer(payload)
                return
            # Unit adapters and legacy embedders may not own a connection outbox.
            try:
                await asyncio.wait_for(client.send(message), timeout=setting('WS_SEND_TIMEOUT', 1))
            except Exception:
                pass
        await asyncio.gather(*(deliver(client) for client in list(self.clients)))
