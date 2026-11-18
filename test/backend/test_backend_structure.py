"""Regression checks for the extracted backend, without devices or cloud calls."""

import asyncio
import base64
from image_fixture import jpeg_bytes
import json
from urllib.parse import unquote
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from backend.mirror_server import MirrorBackend
from backend.paths import MUSIC_DIR, PROJECT_ROOT
from backend.transport import http_server


class BackendStructureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Construct the real facade; replace only resources with external effects.
        self.tts = Mock()
        self.tts.is_speaking = False
        for name, value in {
            "get_lan_ip": Mock(return_value="192.0.2.10"),
            "RealCamera": Mock(),
            "DisplayManager": Mock(),
            "AIEngine": Mock(),
            "get_tts_engine": Mock(return_value=self.tts),
        }.items():
            patcher = patch("backend.mirror_server." + name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.backend = MirrorBackend(host="127.0.0.1", port=18085, http_port=18086)

    async def test_state_is_shared_between_controller_and_transport(self):
        client = SimpleNamespace(send=AsyncMock())
        self.backend.clients = [client]
        await self.backend.set_state(1, text="Thức dậy", sub_state="idle")
        self.assertEqual(json.loads(client.send.call_args.args[0]), {
            "state": 1, "text": "Thức dậy", "subState": "idle", "version": 1, "seq": 1,
        })
        self.assertEqual(self.backend.current_state, 1)
        self.backend.display.turn_on.assert_called_once()

    async def test_prompt_reaches_extracted_media_service(self):
        result = {"action": "PLAY_MEDIA", "title": "Nơi này có anh",
                  "artist": "Sơn Tùng", "state": "playing", "response_text": "Phát nhạc"}
        self.backend.ai.process_user_input = AsyncMock(return_value=result)
        self.backend.play_media = AsyncMock()
        self.backend.broadcast = AsyncMock()
        actual = await self.backend.handle_user_prompt("bật bài Nơi này có anh")
        self.assertIs(actual, result)
        self.backend.play_media.assert_awaited_once_with(
            title=result["title"], artist=result["artist"], state="playing",
            audio_url=None, response_text="Phát nhạc",
        )
        self.assertEqual(self.backend.broadcast.call_args.args[0]["action"], "THINK")

    async def test_photo_session_uses_shared_microphone_and_cancel(self):
        self.backend.mic = Mock()
        self.backend.broadcast = AsyncMock()
        await self.backend.open_photo_preview()
        self.assertTrue(self.backend.photo_mode_active)
        self.backend.mic.start_photo_mode.assert_called_once_with(timeout_sec=60.0)
        self.assertEqual([call.args[0]["action"] for call in self.backend.broadcast.call_args_list],
                         ["OPEN_PHOTO_PREVIEW", "PHOTO_STATE", "TTS_STARTED"])
        await self.backend.cancel_photo_mode(speak=False)
        self.assertFalse(self.backend.photo_mode_active)
        self.backend.mic.stop_photo_mode.assert_called_once()
        self.assertEqual(self.backend.broadcast.call_args.args[0]["action"], "CANCEL_PHOTO")
        await asyncio.sleep(0)  # Let the cancelled photo timeout exit.

    async def test_microphone_callbacks_keep_controller_bridge(self):
        self.backend._loop = asyncio.get_running_loop()
        with patch("backend.controllers.microphone_controller.RealMicrophone") as factory:
            factory.return_value.start.return_value = True
            self.assertTrue(self.backend.start_real_mic())
            self.assertIs(self.backend.mic, factory.return_value)
            callbacks = factory.call_args.kwargs
            self.assertTrue(callable(callbacks["on_speech_detected_callback"]))
            self.tts.set_mic.assert_called_once_with(self.backend.mic)
            self.backend.stop_real_mic()
            factory.return_value.stop.assert_called_once()
            self.assertIsNone(self.backend.mic)

    async def test_websocket_photo_message_is_saved_and_broadcast(self):
        image = jpeg_bytes()
        data_url = "data:image/jpeg;base64," + base64.b64encode(image).decode()
        backend = self.backend
        confirmed = asyncio.Event()

        class Client:
            remote_address = ("127.0.0.1", 12345)
            send = AsyncMock()

            def __aiter__(self):
                async def messages():
                    await backend.open_photo_preview()
                    session_id = backend._photo_session.session_id
                    yield json.dumps({'action': 'PHOTO_PREVIEW_READY', 'photo_session_id': session_id, 'success': True})
                    await backend.start_photo_countdown()
                    yield json.dumps({'action': 'PHOTO_CAPTURE_STARTED', 'photo_session_id': session_id})
                    yield json.dumps({'action': 'CLIENT_PHOTO_CAPTURED', 'photo_session_id': session_id, 'data_url': data_url})
                    await asyncio.wait_for(confirmed.wait(), 2)
                return messages()

        def record(payload):
            if payload.get('action') == 'PHOTO_CAPTURED': confirmed.set()
        backend.broadcast = AsyncMock(side_effect=record)
        backend._build_photo_payload = Mock(return_value={
            "action": "PHOTO_CAPTURED", "photo_url": "http://example.test/photo",
        })
        with TemporaryDirectory() as directory, patch(
            "backend.services.photo_service.SCREENSHOT_DIR", directory,
        ):
            await backend._handle_connection(Client())
            photos = list(Path(directory).glob("photo_*.jpg"))
            self.assertEqual(len(photos), 1)
            self.assertEqual(photos[0].read_bytes(), image)
        self.assertEqual(backend._photo_session.state, 'completed')
        self.assertFalse(backend.clients)

    async def test_server_lifecycle_uses_same_backend_handler(self):
        server = Mock()
        server.wait_closed = AsyncMock()
        self.backend.start_photo_http_server = AsyncMock()
        with patch("backend.transport.websocket_server.websockets.serve",
                   new=AsyncMock(return_value=server)) as serve:
            await self.backend.start_server()
            self.assertEqual(serve.call_args.args, (self.backend._accept_connection, "127.0.0.1", 18085))
            self.assertEqual(serve.call_args.kwargs["max_queue"], 4)
        self.backend.start_photo_http_server.assert_awaited_once()
        await self.backend.stop_server()
        server.close.assert_called_once()
        server.wait_closed.assert_awaited_once()

    @unittest.skipUnless(http_server.HAS_AIOHTTP, "aiohttp is not installed")
    async def test_http_routes_and_local_music_survive_file_move(self):
        runner = Mock(setup=AsyncMock(), cleanup=AsyncMock())
        site = Mock(start=AsyncMock())
        with TemporaryDirectory() as directory, patch.object(
            http_server, "SCREENSHOT_DIR", directory,
        ), patch.object(http_server, "MUSIC_DIR", directory), patch.object(
            http_server.web, "AppRunner", return_value=runner,
        ) as runner_factory, patch.object(http_server.web, "TCPSite", return_value=site):
            await self.backend.start_photo_http_server()
            app = runner_factory.call_args.args[0]
            routes = {route.resource.canonical: route.handler for route in app.router.routes()}
            self.assertTrue({"/", "/gallery", "/view/{filename}", "/stream_music"} <= routes.keys())
            handler = next(route.handler for route in app.router.routes()
                           if route.resource.canonical == "/stream_music" and route.method == "GET")
            self.assertEqual((await handler(SimpleNamespace(query={}, headers={}))).status, 400)
            song = Path(directory, "Sample Music.m4a")
            song.write_bytes(b"cached audio")
            self.backend.find_local_music_track = Mock(return_value={
                "audio_url": "/modules/MMM-StateControl/music/" + song.name,
            })
            response = await handler(SimpleNamespace(query={"q": "Sample Music"}, headers={}))
            self.assertEqual(response.status, 200)
            self.assertEqual(Path(response._path), song)
            self.assertEqual(response.headers["Accept-Ranges"], "bytes")
            await self.backend.stop_server()
            runner.cleanup.assert_awaited_once()

    def test_music_location_is_project_relative(self):
        root = Path(__file__).resolve().parents[2]
        self.assertEqual(Path(PROJECT_ROOT), root)
        self.assertEqual(Path(MUSIC_DIR), root / "modules" / "MMM-StateControl" / "music")

    def test_local_music_lookup_uses_extracted_service(self):
        with TemporaryDirectory() as directory, patch(
            "backend.services.media_service.MUSIC_DIR", directory,
        ):
            Path(directory, "Nơi Này Có Anh.m4a").write_bytes(b"cached audio")
            result = self.backend.find_local_music_track("Nơi này có anh")
            self.assertEqual(unquote(result["audio_url"]), "/modules/MMM-StateControl/music/Nơi Này Có Anh.m4a")
            self.assertNotIn(' ', result['audio_url'])


if __name__ == "__main__":
    unittest.main()
