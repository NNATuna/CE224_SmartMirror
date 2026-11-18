import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient, TestServer
from backend.config import Settings
from backend.transport.access import AccessPolicy
from backend.transport.http_server import PhotoHTTPServerMixin
from backend.services.telemetry import Metrics
from image_fixture import jpeg_bytes

class HTTPPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = TemporaryDirectory(); self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name, 'photo_a.jpg'); self.path.write_bytes(jpeg_bytes())
        class Backend(PhotoHTTPServerMixin):
            def photo_base_url(self): return 'http://mirror.example:8086'
        self.backend = Backend()
        self.backend.access = AccessPolicy(Settings('127.0.0.1', '127.0.0.1', 'x'*32, ('http://localhost:8080',)))
        self.backend.metrics = Metrics()
        self.patches = [patch('backend.transport.http_server.SCREENSHOT_DIR', self.directory.name),
                        patch('backend.transport.http_server.MUSIC_DIR', self.directory.name)]
        for p in self.patches: p.start(); self.addCleanup(p.stop)
        self.client = TestClient(TestServer(self.backend.create_http_app()))
        await self.client.start_server(); self.addAsyncCleanup(self.client.close)

    async def test_gallery_and_raw_photo_require_authorization(self):
        self.assertEqual((await self.client.get('/gallery')).status, 403)
        self.assertEqual((await self.client.get('/photo/photo_a.jpg')).status, 403)
        response = await self.client.get('/gallery', headers={'Authorization': 'Bearer ' + 'x'*32})
        self.assertEqual(response.status, 200)
        self.assertIn('signature=', await response.text())

    async def test_scoped_link_views_downloads_and_local_qr_without_gallery(self):
        access = self.backend.access
        view = access.link('/view/photo_a.jpg', 'photo', 'photo_a.jpg')
        response = await self.client.get(view)
        self.assertEqual(response.status, 200)
        self.assertIn('no-referrer', response.headers['Referrer-Policy'])
        self.assertNotIn('qrserver', await response.text())
        query = view.split('?', 1)[1]
        raw = await self.client.get('/photo/photo_a.jpg?' + query)
        self.assertEqual(await raw.read(), jpeg_bytes())
        qr = await self.client.get('/qr/photo_a.jpg?' + query)
        self.assertEqual(qr.status, 200); self.assertTrue((await qr.read()).startswith(b'\x89PNG'))
        self.assertEqual((await self.client.get('/photo/photo_b.jpg?' + query)).status, 403)
        self.assertEqual((await self.client.get('/gallery?' + query)).status, 403)

    async def test_expired_link_and_hostile_origin_are_denied(self):
        view = self.backend.access.link('/view/photo_a.jpg', 'photo', 'photo_a.jpg')
        self.assertEqual((await self.client.get(view, headers={'Origin': 'https://evil.test'})).status, 403)
        with patch('backend.transport.access.time.time', return_value=1):
            expired = self.backend.access.link('/view/photo_a.jpg', 'photo', 'photo_a.jpg', ttl=1)
        self.assertEqual((await self.client.get(expired)).status, 403)

    async def test_audio_scope_and_cors_allowlist(self):
        signed = self.backend.access.link('/stream_music', 'media', 'id') + '&id=id'
        # Empty source is a normal proxy error after authorization, rather than 403.
        response = await self.client.get(signed, headers={'Origin': 'http://localhost:8080'})
        self.assertEqual(response.status, 404)
        self.assertEqual(response.headers['Access-Control-Allow-Origin'], 'http://localhost:8080')
        self.assertEqual((await self.client.get(signed.replace('id=id', 'id=other'))).status, 403)

    async def test_health_is_local_control_and_does_not_claim_device_readiness(self):
        response = await self.client.get('/health', headers={'Authorization': 'Bearer ' + 'x'*32})
        self.assertEqual(response.status, 200)
        data = await response.json()
        self.assertFalse(data['capabilities']['microphone_open'])
        self.assertFalse(data['capabilities']['camera_constructed'])
