"""BM-11: slow providers must not block the loop or outlive request ownership."""
import asyncio
import threading
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from backend.ai.gemini_router import AIEngine
from backend.utils.execution import Circuit, WorkTimeout, ServiceBusy, budget, run_blocking, call_sync, sdk_http_options
from test_request_coordination import Backend


class DeadlineTests(unittest.IsolatedAsyncioTestCase):
    def test_gemini_server_deadline_keeps_client_timeout_within_budget(self):
        with budget(1):
            options = sdk_http_options()
        self.assertGreater(options.timeout, 0)
        self.assertLessEqual(options.timeout, 1000)
        self.assertEqual(options.headers['X-Server-Timeout'], '10')
        longer = sdk_http_options(12)
        self.assertEqual(longer.timeout, 12000)
        self.assertEqual(longer.headers['X-Server-Timeout'], '12')
        stream = sdk_http_options(20, server_timeout=60)
        self.assertEqual(stream.timeout, 20_000)
        self.assertEqual(stream.headers['X-Server-Timeout'], '60')

    async def test_gemini_uses_remaining_nlu_budget_after_groq(self):
        engine = AIEngine.__new__(AIEngine)
        engine.groq_api_key = 'fake'
        engine.client = object()
        engine._call_groq_nlu = Mock(return_value=None)
        explanation = {'action': 'NONE', 'response_text': 'Ngày này tôn vinh phụ nữ Việt Nam.'}

        def gemini(_):
            time.sleep(.08)
            return explanation

        engine._call_gemini_nlu = gemini
        with patch.dict('os.environ', {'PROVIDER_TIMEOUT': '.03', 'NLU_TIMEOUT': '.35'}):
            result = await engine.process_user_input('Ngày Phụ nữ Việt Nam là gì?')
        self.assertEqual(result, explanation)

    async def test_blocked_sdk_times_out_while_loop_keeps_servicing_interrupts(self):
        release = threading.Event()
        entered = threading.Event()
        self.addCleanup(release.set)
        def provider():
            entered.set()
            release.wait(2)
            return 'late'
        task = asyncio.create_task(run_blocking(provider, key='test.slow', timeout=.04))
        await asyncio.sleep(.01)
        self.assertTrue(entered.is_set())
        heartbeat = AsyncMock()
        await heartbeat()
        with self.assertRaises(WorkTimeout):
            await task
        heartbeat.assert_awaited_once()
        release.set()

    async def test_repeated_timeout_does_not_create_unbounded_threads(self):
        release = threading.Event()
        self.addCleanup(release.set)
        calls = []
        def provider():
            calls.append(1)
            release.wait(2)
        for _ in range(2):
            with self.assertRaises(WorkTimeout):
                await run_blocking(provider, key='test.bounded', timeout=.015)
        with self.assertRaises(ServiceBusy):
            await run_blocking(provider, key='test.bounded', timeout=.015)
        self.assertEqual(len(calls), 2)
        release.set()

    async def test_fallbacks_share_one_deadline(self):
        with budget(.06):
            await run_blocking(lambda: time.sleep(.035), key='test.one', timeout=1)
            with self.assertRaises(WorkTimeout):
                await run_blocking(lambda: time.sleep(.1), key='test.two', timeout=1)

    async def test_request_timeout_discards_even_cancellation_resistant_worker(self):
        backend = Backend()
        entered = asyncio.Event()
        release = asyncio.Event()
        async def operation():
            entered.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                await release.wait()
            backend._ensure_current_request()
            await backend.ai_speak('late')
        with patch.dict('os.environ', {'REQUEST_TIMEOUT': '.04'}):
            task = asyncio.create_task(backend._run_request(operation))
            await entered.wait()
            actual = await asyncio.wait_for(task, .5)
        self.assertEqual(actual['action'], 'REQUEST_FAILED')
        self.assertEqual(backend.current_sub_state, 'idle')
        release.set()
        await asyncio.sleep(0)
        self.assertFalse(any(m.get('response_text') == 'late' for m in backend.messages))

    def test_circuit_cools_down_after_repeated_failures(self):
        circuit = Circuit(threshold=2, cooldown=30)
        circuit.fail('provider')
        self.assertTrue(circuit.allow('provider'))
        circuit.fail('provider')
        self.assertFalse(circuit.allow('provider'))
        circuit.success('provider')
        self.assertTrue(circuit.allow('provider'))

    def test_sync_call_uses_total_budget(self):
        with budget(.02):
            with self.assertRaises(WorkTimeout):
                call_sync(lambda: time.sleep(.1), key='test.sync', timeout=1)

    async def test_knowledge_enrichment_slow_sdk_keeps_event_loop_responsive(self):
        from backend.services.image_search_service import ImageSearchServiceMixin
        service = ImageSearchServiceMixin()
        service.ai = Mock()
        service.ai.is_api_active.return_value = True
        release = threading.Event()
        self.addCleanup(release.set)
        service.ai.client.models.generate_content.side_effect = lambda **kwargs: release.wait(2)
        with patch.dict('os.environ', {'PROVIDER_TIMEOUT': '.02'}):
            task = asyncio.create_task(service.enrich_entity_knowledge('con trâu'))
            await asyncio.sleep(.005)
            self.assertFalse(task.done())
            result = await asyncio.wait_for(task, .3)
        self.assertEqual(result['entity_name'], 'Con Trâu')
        release.set()

    async def test_display_command_is_not_executed_on_event_loop(self):
        backend = Backend()
        backend.display = Mock()
        release = threading.Event()
        self.addCleanup(release.set)
        backend.display.turn_on.side_effect = lambda: release.wait(2)
        with patch.dict('os.environ', {'DISPLAY_TIMEOUT': '.03'}):
            task = asyncio.create_task(backend.set_state(1))
            await asyncio.sleep(.005)
            await asyncio.wait_for(backend.stop_speaking(), .05)
            await asyncio.wait_for(task, .2)
        self.assertEqual(backend.messages[-1]['action'], 'STOP_SPEAKING')
        release.set()

    async def test_tts_stuck_synthesis_reaches_terminal_error(self):
        from tempfile import TemporaryDirectory
        from backend.voice.tts_service import TTSService
        release = threading.Event()
        self.addCleanup(release.set)
        with TemporaryDirectory() as directory, patch.object(TTSService, '_find_audio_player', return_value=['fake']), patch.dict(
            'os.environ', {'TTS_SENTENCE_TIMEOUT': '.02'}):
            service = TTSService(directory)
            service.is_enabled = True
            events = []
            service._generate_audio = lambda text: release.wait(2)
            speech = service.speak('Câu bị treo.', on_event=events.append)
            self.assertTrue(await asyncio.to_thread(speech.done.wait, .3))
            with service._lock:
                self.assertEqual(events[-1], 'error')
            release.set()

    def test_stt_total_includes_cloud_wait_before_local_fallback(self):
        import numpy as np
        from backend.voice.stt_service import HybridSTT
        engine = HybridSTT.__new__(HybridSTT)
        engine.provider = 'groq'
        engine.groq_api_key = 'fake'
        engine.local_stt = Mock()
        engine.local_stt.is_ready = True
        engine.local_stt.transcribe_samples.return_value = ('mở đèn', 99.)
        release = threading.Event()
        self.addCleanup(release.set)
        engine._transcribe_groq = lambda data: release.wait(2)
        with patch.dict('os.environ', {'STT_TIMEOUT': '.15'}):
            text, elapsed = engine.transcribe_samples(np.zeros(320, dtype=np.float32))
        self.assertEqual(text, 'mở đèn')
        self.assertLess(elapsed, .15)
        self.assertGreater(elapsed, .0001)
        release.set()

    def test_sync_provider_circuit_stops_repeated_failed_calls(self):
        from backend.utils.execution import circuit
        provider = Mock(side_effect=TimeoutError('provider timeout'))
        try:
            for _ in range(3):
                with self.assertRaises(TimeoutError):
                    call_sync(provider, key='test.sync.breaker', timeout=.1, breaker=True)
            with self.assertRaises(ServiceBusy):
                call_sync(provider, key='test.sync.breaker', timeout=.1, breaker=True)
            self.assertEqual(provider.call_count, 3)
        finally:
            circuit.success('test.sync.breaker')

    async def test_tts_cache_still_works_when_native_provider_is_cooling_down(self):
        import hashlib
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from backend.voice.tts_service import TTSService
        from backend.utils.execution import circuit
        text = 'Mình chưa chọn được bản phù hợp.'
        with TemporaryDirectory() as directory, patch.object(TTSService, '_find_audio_player', return_value=['fake']), patch(
            'backend.voice.tts_service.subprocess.Popen') as player:
            path = Path(directory, hashlib.md5(text.lower().encode()).hexdigest() + '.mp3')
            path.write_bytes(b'cached' * 300)
            player.return_value.returncode = 0
            player.return_value.poll.return_value = 0
            service = TTSService(directory)
            service.is_enabled = True
            service._generate_audio = Mock(side_effect=AssertionError('no network synthesis'))
            for _ in range(3): circuit.fail('tts.synthesis')
            try:
                speech = service.speak(text)
                self.assertTrue(await asyncio.to_thread(speech.done.wait, .5))
                service._generate_audio.assert_not_called()
                player.assert_called_once()
            finally:
                circuit.success('tts.synthesis')

    async def test_request_timeout_cancels_an_open_photo_session(self):
        backend = Backend()
        backend.clients = set()
        backend._client_ids = {}
        async def operation():
            await backend.open_photo_preview()
            await asyncio.Event().wait()
        with patch.dict('os.environ', {'REQUEST_TIMEOUT': '.04'}):
            result = await asyncio.wait_for(backend._run_request(operation), .5)
        self.assertEqual(result['action'], 'REQUEST_FAILED')
        self.assertFalse(backend.photo_mode_active)
        self.assertEqual(backend._photo_session.state, 'cancelled')
        self.assertIsNone(backend._photo_timeout_task)
