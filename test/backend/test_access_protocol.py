import base64
import io
import json
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit, parse_qs
from backend.config import Settings
from backend.transport.access import AccessPolicy
from backend.transport.protocol import decode_image, validate_command, ProtocolError, RateLimit
from backend.transport.outbox import Outbox

class AccessTests(unittest.TestCase):
    def setUp(self):
        self.policy = AccessPolicy(Settings('127.0.0.1', '127.0.0.1', '', ('http://localhost:8080',)))

    def test_control_origin_peer_and_token(self):
        self.assertTrue(self.policy.control('127.0.0.1', 'http://localhost:8080'))
        self.assertFalse(self.policy.control('127.0.0.1', 'https://evil.test'))
        self.assertFalse(self.policy.control('192.168.1.3', None))
        self.policy = AccessPolicy(Settings('0.0.0.0', '0.0.0.0', 'x'*32, ('http://localhost:8080',)))
        self.assertFalse(self.policy.control('192.168.1.3', None))
        self.assertTrue(self.policy.control('192.168.1.3', None, 'x'*32))

    def test_links_are_scoped_and_expire(self):
        with patch('backend.transport.access.time.time', return_value=100):
            link = self.policy.link('/view/photo_a.jpg', 'photo', 'photo_a.jpg', ttl=10)
            query = {k: v[0] for k, v in parse_qs(urlsplit(link).query).items()}
            self.assertTrue(self.policy.verify('photo', 'photo_a.jpg', query))
            self.assertFalse(self.policy.verify('photo', 'photo_b.jpg', query))
            self.assertFalse(self.policy.verify('media', 'photo_a.jpg', query))
        with patch('backend.transport.access.time.time', return_value=111):
            self.assertFalse(self.policy.verify('photo', 'photo_a.jpg', query))

    def test_network_control_requires_secret(self):
        with patch.dict('os.environ', {'BACKEND_TOKEN': ''}):
            with self.assertRaises(ValueError): Settings.from_env('0.0.0.0')

    def test_schema_and_rate_limit(self):
        for data in ([], {'action': 'EXEC'}, {'action': 'PING', 'version': 99},
                     {'action': 'CLIENT_PHOTO_CAPTURED', 'data_url': 2},
                     {'action': 'MEDIA_PLAYBACK', 'play_id': 'x', 'state': '<script>'}):
            with self.assertRaises(ProtocolError): validate_command(data)
        self.assertEqual(validate_command({'action': 'PING'})['action'], 'PING')
        rate = RateLimit(count=2)
        self.assertTrue(rate.accept()); self.assertTrue(rate.accept()); self.assertFalse(rate.accept())

    def test_image_decode_checks_format_bytes_pixels(self):
        from PIL import Image
        output = io.BytesIO(); Image.new('RGB', (2, 2)).save(output, 'JPEG')
        good = 'data:image/jpeg;base64,' + base64.b64encode(output.getvalue()).decode()
        self.assertEqual(decode_image(good), output.getvalue())
        for bad in ('data:image/jpeg;base64,dGVzdA==', good.replace('jpeg', 'png'),
                    'data:text/html;base64,AAAA', 'data:image/jpeg;base64,' + 'A'*6_300_000):
            with self.assertRaises(ProtocolError): decode_image(bad)

class OutboxTests(unittest.IsolatedAsyncioTestCase):
    async def test_telemetry_coalesces_and_controls_are_bounded(self):
        socket = AsyncMock()
        outbox = Outbox(socket, capacity=2)
        for n in range(1000): outbox.offer({'type': 'amplitude', 'value': n})
        self.assertEqual(outbox.amplitude['value'], 999)
        self.assertEqual(outbox.queue.qsize(), 0)
        self.assertTrue(outbox.offer({'action': 'A'})); self.assertTrue(outbox.offer({'action': 'B'}))
        self.assertFalse(outbox.offer({'action': 'C'}))
        await outbox.close()

class SocketIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import websockets
        from test_request_coordination import Backend
        from backend.transport.websocket_server import WebSocketServerMixin
        self.backend = Backend()
        self.backend.clients = set()
        self.backend.access = AccessPolicy(Settings('127.0.0.1', '127.0.0.1', 'x'*32, ('http://localhost:8080',)))
        self.backend._media_playback = {'playback_id': 'current', 'state': 'paused'}
        self.backend._smart_home = {'status': 'simulated', 'devices': []}
        self.server = await websockets.serve(self.backend._accept_connection, '127.0.0.1', 0, max_size=1024)
        self.addAsyncCleanup(self.close_server)
        self.url = 'ws://127.0.0.1:' + str(self.server.sockets[0].getsockname()[1])

    async def close_server(self):
        self.server.close()
        await self.server.wait_closed()

    async def test_auth_origin_snapshot_schema_and_ack(self):
        import websockets
        async with websockets.connect(self.url, origin='http://localhost:8080') as socket:
            await socket.send(json.dumps({'action': 'AUTH', 'token': 'x'*32}))
            snapshot = json.loads(await socket.recv())
            self.assertEqual(snapshot['version'], 1)
            self.assertEqual(snapshot['media']['playback_id'], 'current')
            self.assertEqual(snapshot['smart_home']['status'], 'simulated')
            await socket.send('[]')
            self.assertEqual(json.loads(await socket.recv())['action'], 'PROTOCOL_ERROR')
            await socket.send(json.dumps({'action': 'PING', 'version': 1, 'message_id': 'ping1'}))
            ack = json.loads(await socket.recv())
            self.assertEqual((ack['action'], ack['message_id'], ack['status']), ('ACK', 'ping1', 'handled'))
            await socket.send(json.dumps({'action': 'PING', 'version': 1, 'message_id': 'ping1'}))
            self.assertEqual(json.loads(await socket.recv())['status'], 'duplicate')

    async def test_bad_token_and_untrusted_origin_cannot_control(self):
        import websockets
        for origin, token in [('https://evil.test', 'x'*32), ('http://localhost:8080', 'wrong')]:
            async with websockets.connect(self.url, origin=origin) as socket:
                try:
                    await socket.send(json.dumps({'action': 'AUTH', 'token': token}))
                    await socket.recv()
                    self.fail('Unauthorized connection accepted')
                except websockets.exceptions.ConnectionClosed as exc:
                    self.assertEqual(exc.code, 1008)
        self.assertFalse(self.backend.clients)

    async def test_slow_client_does_not_block_fast_outbox(self):
        import asyncio
        from backend.transport.websocket_server import WebSocketServerMixin
        slow, fast = AsyncMock(), AsyncMock()
        blocked = asyncio.Event()
        slow.send.side_effect = lambda _: blocked.wait()
        # Use actual async delay, rather than returning an unawaited coroutine from a mock.
        async def wait_send(_): await blocked.wait()
        slow.send.side_effect = wait_send
        self.backend.clients = {slow, fast}
        self.backend._outboxes = {slow: Outbox(slow, timeout=.03), fast: Outbox(fast)}
        self.addAsyncCleanup(self.backend._outboxes[slow].close)
        self.addAsyncCleanup(self.backend._outboxes[fast].close)
        await WebSocketServerMixin.broadcast(self.backend, {'action': 'IDLE'})
        await asyncio.sleep(.01)
        self.assertTrue(fast.send.await_count)
        await asyncio.sleep(.04)
        self.assertTrue(self.backend._outboxes[slow].closed)

class TLSTests(unittest.TestCase):
    def test_image_search_requires_hostname_and_certificate_verification(self):
        import ssl
        from backend.services.image_search_service import _verify_image_url
        def reject(request, *, context, timeout):
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            raise ssl.SSLCertVerificationError('untrusted certificate')
        with patch('backend.services.image_search_service.urllib.request.urlopen', side_effect=reject):
            self.assertFalse(_verify_image_url('https://image.invalid/photo.jpg'))
