"""Request cancellation and TTS protocol checks without devices or cloud calls."""

import asyncio
import base64
from image_fixture import jpeg_bytes
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from backend.controllers.conversation_controller import ConversationControllerMixin
from backend.controllers.microphone_controller import MicrophoneControllerMixin
from backend.controllers.request_session import RequestSession, current_request
from backend.controllers.state_controller import StateControllerMixin
from backend.transport.websocket_server import WebSocketServerMixin
from backend.voice.tts_service import TTSService
from backend.services.photo_service import PhotoServiceMixin
from backend.services.media_service import MediaServiceMixin


class Backend(MediaServiceMixin, PhotoServiceMixin, StateControllerMixin, ConversationControllerMixin, MicrophoneControllerMixin,
              WebSocketServerMixin):
    def __init__(self):
        self.current_state = 1
        self.current_sub_state = 'idle'
        self._request = None
        self._speech_id = None
        self._listen_timeout_task = None
        self._loop = asyncio.get_running_loop()
        self.photo_mode_active = False
        self.mic = None
        self.display = None
        self.tts = Mock()
        self.ai = Mock()
        self.ai.is_api_active.return_value = False
        self.messages = []
        self.broadcast = AsyncMock(side_effect=lambda data: self.messages.append(dict(data)))


class RequestCoordinationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.backend = Backend()
        self.addAsyncCleanup(self.cleanup)

    async def cleanup(self):
        self.backend._cancel_current_request()
        await asyncio.sleep(0)

    async def wait_for_thread(self, event):
        self.assertTrue(await asyncio.to_thread(event.wait, 2))

    async def test_new_prompt_discards_late_nlu_even_if_provider_suppresses_cancel(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def nlu(text):
            if text == 'yêu cầu A':
                started.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    await release.wait()
            return {'action': 'NONE', 'response_text': text}

        self.backend.ai.process_user_input = nlu
        a = asyncio.create_task(self.backend.handle_user_prompt('yêu cầu A'))
        await started.wait()
        old = self.backend._request
        b = await self.backend.handle_user_prompt('yêu cầu B')
        release.set()
        result_a = await asyncio.wait_for(a, 2)
        self.assertEqual(result_a['action'], 'CANCELLED')
        self.assertEqual(b['response_text'], 'yêu cầu B')
        self.assertTrue(old.cancelled.is_set())
        self.assertEqual([m.get('response_text') for m in self.backend.messages if m.get('action') == 'NONE'],
                         ['yêu cầu B'])
        self.assertEqual(self.backend.tts.speak.call_count, 1)
        self.assertEqual(self.backend.current_sub_state, 'speaking')

    async def test_stop_cancels_pending_nlu_and_preserves_callers_task(self):
        entered = asyncio.Event()

        async def nlu(text):
            entered.set()
            await asyncio.Event().wait()

        self.backend.ai.process_user_input = nlu
        prompt = asyncio.create_task(self.backend.handle_user_prompt('câu hỏi'))
        await entered.wait()
        await self.backend.stop_speaking()
        self.assertEqual((await asyncio.wait_for(prompt, 2))['action'], 'CANCELLED')
        self.assertFalse(prompt.cancelled())
        self.assertEqual(self.backend.current_sub_state, 'idle')
        self.assertEqual(self.backend.messages[-1]['action'], 'STOP_SPEAKING')

    async def test_wakeword_cancels_thinking_before_starting_listen(self):
        entered = asyncio.Event()

        async def nlu(text):
            entered.set()
            await asyncio.Event().wait()

        self.backend.ai.process_user_input = nlu
        prompt = asyncio.create_task(self.backend.handle_user_prompt('câu hỏi'))
        await entered.wait()
        await self.backend.handle_wakeword_triggered()
        self.assertEqual((await prompt)['action'], 'CANCELLED')
        self.assertEqual(self.backend.current_sub_state, 'listening')
        self.assertEqual([m.get('action') for m in self.backend.messages if m.get('action')],
                         ['THINK', 'WAKEWORD_TRIGGERED', 'LISTEN'])

    async def test_old_speech_completion_cannot_idle_new_speech(self):
        self.backend._request = RequestSession()
        await self.backend.ai_speak('A')
        old_id = self.backend._speech_id
        old_callback = self.backend.tts.speak.call_args.kwargs['on_event']
        await self.backend.ai_speak('B')
        new_id = self.backend._speech_id
        old_callback('finished')
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        self.assertNotEqual(old_id, new_id)
        self.assertEqual(self.backend._speech_id, new_id)
        self.assertEqual(self.backend.current_sub_state, 'speaking')
        self.assertFalse(any(m.get('action') == 'TTS_FINISHED' for m in self.backend.messages))
        await self.backend._handle_tts_finished(new_id, self.backend._request)
        self.assertEqual(self.backend.current_sub_state, 'idle')
        self.assertEqual(self.backend.messages[-1]['action'], 'TTS_FINISHED')

    async def test_tts_error_and_missing_engine_always_emit_terminal_status(self):
        for mode in ('error', 'missing'):
            with self.subTest(mode=mode):
                self.backend.tts = None if mode == 'missing' else Mock()
                if self.backend.tts:
                    self.backend.tts.speak.side_effect = RuntimeError('failed')
                self.backend.messages.clear()
                await self.backend.ai_speak('Câu trả lời')
                self.assertEqual([m.get('action') for m in self.backend.messages if m.get('action')],
                                 ['NONE', 'TTS_STARTED', 'TTS_FINISHED' if mode == 'missing' else 'TTS_ERROR'])
                self.assertEqual(self.backend.current_sub_state, 'idle')

    async def test_story_stops_producer_and_never_finishes_into_new_request(self):
        entered = threading.Event()
        release = threading.Event()
        closed = threading.Event()
        self.addCleanup(release.set)

        def stream(prompt):
            try:
                yield 'Câu đầu tiên. Câu thứ hai!'
                entered.set()
                release.wait(2)
                yield 'KẾT QUẢ MUỘN.'
            finally:
                closed.set()

        self.backend.ai.is_api_active.return_value = True
        self.backend.ai.stream_response = stream
        self.backend.ai.process_user_input = AsyncMock(return_value={'action': 'NONE', 'response_text': 'B'})
        story = asyncio.create_task(self.backend.handle_user_prompt('kể chuyện A'))
        await self.wait_for_thread(entered)
        await self.backend.stop_speaking()
        self.assertEqual((await story)['action'], 'CANCELLED')
        await self.backend.handle_user_prompt('câu hỏi B')
        start_b = len(self.backend.messages)
        release.set()
        await self.wait_for_thread(closed)
        await asyncio.sleep(0)
        self.assertEqual(len(self.backend.messages), start_b)
        self.assertFalse(any(m.get('action') == 'STREAM_FINISH' for m in self.backend.messages))
        self.assertFalse(any('KẾT QUẢ MUỘN' in m.get('chunk', '') for m in self.backend.messages))
        self.backend.tts.finish_streaming.assert_not_called()

    async def test_story_splits_multiple_short_sentences_and_preserves_tail(self):
        self.backend.ai.stream_response.return_value = iter(['A. B! C?', ' Phần đuôi'])
        await self.backend.stream_ai_story('truyện')
        self.assertEqual([c.args[0] for c in self.backend.tts.feed_sentence.call_args_list],
                         ['A.', 'B!', 'C?', 'Phần đuôi'])
        speech = self.backend.tts.start_streaming_speech.return_value
        self.backend.tts.finish_streaming.assert_called_once_with(session=speech)
        self.assertEqual(self.backend.messages[-1]['action'], 'STREAM_FINISH')
        # Text producer completion must not finish audio state.
        self.assertEqual(self.backend.current_sub_state, 'speaking')

    async def test_story_generator_failure_terminates_stream_with_error(self):
        def stream(prompt):
            yield 'Câu đầu.'
            raise RuntimeError('provider failed')

        self.backend.ai.stream_response = stream
        await self.backend.stream_ai_story('truyện')
        speech = self.backend.tts.start_streaming_speech.return_value
        self.assertTrue(speech.failed)
        self.backend.tts.finish_streaming.assert_called_once_with(session=speech)
        self.assertEqual(self.backend.messages[-1]['status'], 'error')

    async def test_broadcast_rejects_old_request_and_tags_current_request(self):
        client = SimpleNamespace(send=AsyncMock())
        self.backend.clients = [client]
        self.backend.port = 8085
        current = RequestSession()
        old = RequestSession()
        self.backend._request = current
        token = current_request.set(old)
        try:
            with self.assertRaises(asyncio.CancelledError):
                await WebSocketServerMixin.broadcast(self.backend, {'action': 'STREAM_CHUNK'})
        finally:
            current_request.reset(token)
        client.send.assert_not_awaited()
        await WebSocketServerMixin.broadcast(self.backend, {'action': 'THINK'})
        self.assertEqual(json.loads(client.send.call_args.args[0])['request_id'], current.request_id)

    async def test_stale_amplitude_is_dropped(self):
        self.backend._speech_id = 'B'
        await self.backend._send_tts_amplitude(0.0, 'A')
        self.backend.broadcast.assert_not_awaited()
        await self.backend._send_tts_amplitude(0.4, 'B')
        self.assertEqual(self.backend.messages[-1]['speech_id'], 'B')

    async def test_wakeword_preserves_existing_camera_preview(self):
        self.backend.photo_mode_active = True
        self.backend.cancel_photo_mode = AsyncMock()
        await self.backend.handle_wakeword_triggered()
        self.backend.cancel_photo_mode.assert_not_awaited()
        self.assertTrue(self.backend.photo_mode_active)
        self.assertEqual(self.backend.current_sub_state, 'listening')

    async def test_real_tts_worker_delivers_completion_to_backend_event_loop(self):
        finished = asyncio.Event()

        def record(payload):
            self.backend.messages.append(dict(payload))
            if payload.get('action') == 'TTS_FINISHED':
                finished.set()

        self.backend.broadcast.side_effect = record
        with TemporaryDirectory() as directory, patch.object(
            TTSService, '_find_audio_player', return_value=['fake-player'],
        ), patch('backend.voice.tts_service.subprocess.Popen') as player:
            player.return_value.wait.return_value = 0
            player.return_value.poll.return_value = 0
            path = Path(directory, 'audio.mp3')
            path.write_bytes(b'fake')
            self.backend.tts = TTSService(directory)
            self.backend.tts.is_enabled = True
            self.backend.tts._generate_audio_file = Mock(return_value=str(path))
            self.backend.ai.process_user_input = AsyncMock(return_value={
                'action': 'NONE', 'response_text': 'Câu thứ nhất. Câu thứ hai.',
            })
            await self.backend.handle_user_prompt('câu hỏi')
            await asyncio.wait_for(finished.wait(), 2)
            self.assertEqual(player.call_count, 2)
            self.assertEqual(self.backend.current_sub_state, 'idle')
            events = [m for m in self.backend.messages if m.get('action') in ('TTS_STARTED', 'TTS_FINISHED')]
            self.assertEqual([m['action'] for m in events], ['TTS_STARTED', 'TTS_FINISHED'])
            self.assertEqual(events[0]['speech_id'], events[1]['speech_id'])
            self.assertEqual(events[1]['request_id'], self.backend._request.request_id)

    async def test_websocket_keeps_receiving_stop_while_vision_is_pending(self):
        entered = asyncio.Event()
        cancelled = asyncio.Event()
        self.backend.clients = set()
        self.backend._request = RequestSession()
        self.backend.ai.is_api_active.return_value = True
        request_id = self.backend._request.request_id

        async def analyze(path):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        self.backend.ai.analyze_vision_with_gemini = analyze
        data_url = 'data:image/jpeg;base64,' + base64.b64encode(jpeg_bytes()).decode()

        class Client:
            remote_address = ('127.0.0.1', 1234)
            send = AsyncMock()

            def __aiter__(self):
                async def messages():
                    yield json.dumps({'action': 'CLIENT_VISION_FRAME', 'request_id': request_id,
                                      'data_url': data_url})
                    await asyncio.wait_for(entered.wait(), 2)
                    yield json.dumps({'action': 'STOP_SPEAKING', 'request_id': request_id})
                    await asyncio.wait_for(cancelled.wait(), 2)
                return messages()

        with TemporaryDirectory() as directory, patch(
            'backend.services.photo_service.SCREENSHOT_DIR', directory,
        ):
            await asyncio.wait_for(self.backend._handle_connection(Client()), 2)
        self.assertTrue(cancelled.is_set())
        self.assertFalse(any(m.get('action') == 'VISION_RESULT' for m in self.backend.messages))
        self.assertEqual(self.backend.messages[-1]['action'], 'STOP_SPEAKING')
        self.backend.tts.speak.assert_not_called()

    async def test_websocket_rejects_messages_from_obsolete_request(self):
        self.backend.clients = set()
        self.backend._request = RequestSession()
        self.backend._handle_client_action = AsyncMock()

        class Client:
            remote_address = ('127.0.0.1', 1234)
            send = AsyncMock()

            def __aiter__(self):
                async def messages():
                    yield json.dumps({'action': 'STOP_SPEAKING', 'request_id': 'old'})
                    yield json.dumps({'action': 'CLIENT_VISION_FRAME', 'request_id': 'old'})
                return messages()

        await self.backend._handle_connection(Client())
        self.backend._handle_client_action.assert_not_awaited()
        self.assertFalse(self.backend._request.cancelled.is_set())
