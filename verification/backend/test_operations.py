"""Offline fault cases for operations, device confirmation and bounded recording."""
import asyncio
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
import numpy as np
from backend.services.smart_home import SimulatedDevices, HTTPDevices
from backend.services.maintenance import CachePolicy
from backend.services.telemetry import Metrics
from backend.controllers.lifecycle import LifecycleMixin
from backend.voice.audio_recorder import AudioRecorder
from backend.voice.pulse_capture import CaptureSource, input_sources
from backend.voice.tts_service import TTSService
from backend.services.calendar_service import CalendarService
from backend.controllers.request_session import RuntimeStateOwner
from test_request_coordination import Backend

class OperationsTests(unittest.TestCase):
    def test_smart_home_simulation_is_labelled(self):
        result = SimulatedDevices().apply([{'name': 'Đèn', 'status': 'ON'}])
        self.assertEqual(result['status'], 'simulated')
        self.assertIn('mô phỏng', result['response_text'])

    def test_device_needs_readback_and_handles_failure(self):
        registry = {'Đèn': {'url': 'https://device.invalid/control', 'allowed_states': ['ON', 'OFF']}}
        command = Mock(status=202); command.__enter__ = Mock(return_value=command); command.__exit__ = Mock()
        def readback(value):
            response = Mock(); response.read.return_value = json.dumps({'status': value}).encode()
            response.__enter__ = Mock(return_value=response); response.__exit__ = Mock()
            return response
        for actual, expected in [('ON', 'confirmed'), ('OFF', 'unavailable')]:
            opener = Mock(side_effect=[command, readback(actual)])
            result = HTTPDevices(registry, opener).apply([{'name': 'Đèn', 'status': 'ON'}])
            self.assertEqual(result['status'], expected)
            self.assertEqual(opener.call_count, 2)
        result = HTTPDevices(registry, Mock(side_effect=TimeoutError())).apply([{'name': 'Đèn', 'status': 'ON'}])
        self.assertEqual(result['devices'][0]['status'], 'UNKNOWN')
        opener = Mock()
        HTTPDevices(registry, opener).apply([{'name': 'Unknown', 'status': 'ON'}])
        opener.assert_not_called()

    def test_cache_prunes_expired_and_oldest_but_keeps_unknown_and_protected(self):
        with TemporaryDirectory() as folder:
            for name in ('old.mp3', 'new.mp3', 'partial.tmp', 'personal.jpg', 'active.mp3'):
                Path(folder, name).write_bytes(b'1234')
            past = time.time() - 7200
            os.utime(Path(folder, 'old.mp3'), (past, past))
            os.utime(Path(folder, 'partial.tmp'), (past, past))
            policy = CachePolicy(folder, ttl=3600, max_bytes=3, suffixes=('.mp3',))
            policy.prune(protected=[Path(folder, 'active.mp3')])
            self.assertEqual({p.name for p in Path(folder).iterdir()}, {'personal.jpg', 'active.mp3'})

    def test_photo_retention_is_opt_in_and_crashed_vision_expires(self):
        with TemporaryDirectory() as folder:
            for name in ('photo_a.jpg', 'vision-crash.jpg'):
                p = Path(folder, name); p.write_bytes(b'x'); os.utime(p, (1, 1))
            CachePolicy(folder, ttl=0, max_bytes=0, suffixes=('.jpg',), temporary_prefixes=('vision-',)).prune()
            self.assertTrue(Path(folder, 'photo_a.jpg').exists())
            self.assertFalse(Path(folder, 'vision-crash.jpg').exists())

    def test_metrics_are_bounded_and_percentiles_have_stage_names(self):
        metric = Metrics(capacity=2)
        for name in ('a', 'b', 'c'):
            metric.mark(name, 'request_start'); metric.mark(name, 'nlu_complete')
        metric.mark('c', 'failed', 'timeout')
        data = metric.summary()
        self.assertEqual(data['requests_retained'], 2)
        self.assertEqual(data['errors'], {'timeout': 1})
        self.assertEqual(data['milliseconds_from_request_start']['nlu_complete']['count'], 2)
        self.assertNotIn('a', metric.requests)

    def test_runtime_state_has_one_owner(self):
        owner = RuntimeStateOwner(); owner.current_state = 1; owner._speech_id = 'speech'
        self.assertEqual(owner.runtime.state, 1)
        owner.runtime.sub_state = 'speaking'
        self.assertEqual(owner.current_sub_state, 'speaking')

    def test_no_calendar_source_does_not_use_personal_cache(self):
        with patch.dict(os.environ, {'CALENDAR_ICAL_URL': ''}), patch.object(CalendarService, '_fetch_ical') as fetch:
            service = CalendarService()
            self.assertEqual(service.status, 'unavailable')
            fetch.assert_not_called()

    def mic(self):
        return AudioRecorder(enable_wakeword=False, device_index=0, enable_live_display=False)

    def test_pulse_sources_rank_gocheck_over_same_named_camera_and_skip_speaker(self):
        def source(name, vendor='', product='', card=None, bus='usb'):
            return {'name': name, 'description': 'USB Composite Device', 'properties': {
                'alsa.card': card, 'device.vendor.id': vendor, 'device.product.id': product, 'device.bus': bus}}

        sources = [source('camera', '0x4c4a', '0x4a55', '2'),
                   source('speaker', bus='bluetooth'), source('speaker.monitor', bus='bluetooth'),
                   source('gocheck', '0x4c4a', '0x4155', '3')]
        with patch('backend.voice.pulse_capture.shutil.which', return_value='/bin/tool'), patch(
            'backend.voice.pulse_capture.subprocess.run', return_value=SimpleNamespace(stdout=json.dumps(sources))
        ):
            self.assertEqual([item.name for item in input_sources('4c4a:4155')], ['gocheck', 'camera'])
            self.assertEqual([item.name for item in input_sources('not present')], ['camera', 'gocheck'])

    def test_preferred_microphone_switch_preserves_working_camera_until_ready(self):
        camera = CaptureSource('camera', 'Camera', False, True)
        preferred = CaptureSource('gocheck', 'GoCheck', True, True)

        class FakePulseStream:
            fail_preferred = True

            def __init__(self, source, rate, block, callback):
                self.source = source
                self.rate = rate
                self.active = False

            def start(self):
                if self.source.preferred and self.fail_preferred:
                    raise OSError('no PCM')
                self.active = True

            def close(self):
                self.active = False

            def activate(self):
                pass

        with patch.dict(os.environ, {'MIC_PREFERRED_SOURCE': '4c4a:4155', 'MIC_DEVICE_INDEX': ''}), patch(
            'backend.voice.audio_recorder.PulseInputStream', FakePulseStream
        ), patch('backend.voice.audio_recorder.input_sources', return_value=[camera]) as sources:
            mic = AudioRecorder(enable_wakeword=False, enable_live_display=False)
            try:
                self.assertTrue(mic.start())
                fallback = mic.stream
                sources.return_value = [preferred, camera]
                mic.refresh_source(lambda: True)
                self.assertIs(mic.stream, fallback)
                self.assertTrue(fallback.active)

                FakePulseStream.fail_preferred = False
                mic.refresh_source(lambda: False)
                self.assertIs(mic.stream, fallback)
                mic.refresh_source(lambda: True)
                self.assertFalse(fallback.active)
                self.assertEqual(mic.stream.source, preferred)
                self.assertEqual(mic.stream.rate, 16000)

                sources.return_value = [camera]
                mic.refresh_source(lambda: True)
                self.assertFalse(mic.is_running)
                self.assertTrue(mic.start())
                self.assertEqual(mic.stream.source, camera)
            finally:
                mic.stop()

    def test_microphone_callback_only_queues_and_counts_overflow(self):
        mic = self.mic(); mic.is_running = True
        mic._process_audio = Mock()
        frame = np.zeros((1280, 1), dtype=np.float32)
        for _ in range(20): mic._audio_callback(frame, 1280, None, False)
        self.assertEqual(mic._audio_queue.qsize(), 16)
        self.assertEqual(mic.dropped_frames, 4*1280)
        mic._process_audio.assert_not_called()
        mic.stop()

    def test_listen_timeout_and_no_fixed_wakeword_gap(self):
        mic = self.mic(); mic.enable_wakeword = True
        with patch('backend.voice.audio_recorder.time.time', return_value=100):
            mic.start_listening(timeout_sec=12)
            self.assertEqual(mic._wake_ignore_until, 100)
            mic._process_vad(np.zeros(1280), 0, 108)
            self.assertTrue(mic.is_listening_for_command)
            mic._process_vad(np.zeros(1280), 0, 113)
            self.assertFalse(mic.is_listening_for_command)

    def test_duplicate_start_does_not_discard_first_command_frames(self):
        mic = self.mic(); mic.enable_wakeword = True
        with patch('backend.voice.audio_recorder.time.time', return_value=100):
            mic.start_listening(10)
            mic.speech_buffer.append(np.ones(1280))
            mic.start_listening(10)
        self.assertEqual(len(mic.speech_buffer), 1)
        self.assertGreaterEqual(mic.max_speech_duration, 15)

    def test_tts_shutdown_stops_workers_and_rejects_new_speech(self):
        with TemporaryDirectory() as folder:
            tts = TTSService(folder)
            tts.shutdown()
            self.assertTrue(all(not worker.is_alive() for worker in tts._workers))
            with self.assertRaises(RuntimeError): tts.speak('Xin chào')

class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_shutdown_releases_each_resource_once(self):
        class Service(LifecycleMixin): pass
        service = Service()
        service._closing = False
        service._cancel_current_request = Mock()
        service.photo_mode_active = False
        service.stop_real_mic = Mock()
        service.tts = Mock(); service.camera = Mock(); service.display = Mock()
        service.stop_server = AsyncMock()
        task = asyncio.create_task(asyncio.sleep(100))
        service._background_tasks = [task]
        await service.shutdown(); await service.shutdown()
        self.assertTrue(task.cancelled())
        service.stop_real_mic.assert_called_once()
        service.tts.shutdown.assert_called_once()
        service.camera.release.assert_called_once()
        service.display.turn_on.assert_called_once()
        service.stop_server.assert_awaited_once()

    async def test_smart_home_never_speaks_model_success_before_adapter(self):
        backend = Backend(); backend.device_adapter = SimulatedDevices()
        backend._speak_response = AsyncMock()
        result = await backend.update_smart_home([{'name': 'Đèn', 'status': 'ON'}], 'Đã bật đèn thật!')
        self.assertEqual(result['status'], 'simulated')
        self.assertNotIn('Đã bật đèn thật', backend._speak_response.call_args.args[0])
        self.assertEqual(backend._smart_home['status'], 'simulated')

    async def test_microphone_watchdog_retries_with_backoff(self):
        class Service(LifecycleMixin): pass
        service = Service(); service._closing = False; service.mic = None
        delays = []
        original_sleep = asyncio.sleep
        async def sleep(seconds):
            delays.append(seconds)
            if len(delays) == 3: service._closing = True
            await original_sleep(0)
        def start():
            if service.start_real_mic.call_count == 1: return False
            service.mic = SimpleNamespace(is_running=True, stream=SimpleNamespace(active=True), _last_callback_time=time.time())
            return True
        service.start_real_mic = Mock(side_effect=start)
        with patch('backend.controllers.lifecycle.asyncio.sleep', side_effect=sleep):
            await service._microphone_watchdog()
        self.assertEqual(delays, [1, 2, 1])
        self.assertEqual(service.start_real_mic.call_count, 2)

    async def test_microphone_hot_unplug_releases_old_stream_before_retry(self):
        class Service(LifecycleMixin): pass
        service = Service(); service._closing = False
        service.mic = SimpleNamespace(is_running=True, stream=SimpleNamespace(active=False), _last_callback_time=time.time())
        original_sleep = asyncio.sleep
        async def sleep(seconds): await original_sleep(0)
        def stop(): service.mic = None
        def start(): service._closing = True; return False
        service.stop_real_mic = Mock(side_effect=stop); service.start_real_mic = Mock(side_effect=start)
        with patch('backend.controllers.lifecycle.asyncio.sleep', side_effect=sleep):
            await service._microphone_watchdog()
        service.stop_real_mic.assert_called_once(); service.start_real_mic.assert_called_once()

    async def test_late_holiday_table_does_not_guess_a_lunar_date(self):
        from datetime import date
        from backend.ai.gemini_router import calculate_holiday_countdown
        result = calculate_holiday_countdown('còn mấy ngày nữa đến tết', ref_date=date(2040, 1, 1))
        self.assertEqual(result['status'], 'unavailable')
        self.assertNotIn('days_left', result)

    async def test_request_trace_keeps_voice_and_routing_timelines(self):
        backend = Backend(); backend.metrics = Metrics()
        now = time.monotonic()
        async def mark_player():
            backend.metrics.mark(backend._request.request_id, 'tts_player_started', timestamp=now+.05)

        await backend._run_request(mark_player, voice_started=now-.2, voice_endpoint=now-.1)
        data = backend.metrics.summary()
        self.assertGreaterEqual(data['milliseconds_from_wakeword']['endpoint']['p50'], 99)
        self.assertNotIn('endpoint', data['milliseconds_from_request_start'])
        self.assertEqual(data['milliseconds_from_speech_endpoint']['tts_player_started']['p50'], 150.0)

    async def test_io_failure_is_counted_without_storing_input(self):
        from backend.utils.io_metrics import IOStats
        stats = IOStats()
        with self.assertRaises(TimeoutError):
            with stats.record('provider'):
                raise TimeoutError('secret provider payload')
        data = stats.snapshot()
        self.assertEqual(data['provider']['errors'], {'TimeoutError': 1})
        self.assertNotIn('secret', json.dumps(data))

    async def test_resources_can_be_injected_without_constructing_hardware(self):
        from backend.mirror_server import MirrorBackend
        with patch('backend.mirror_server.RealCamera') as camera, patch('backend.mirror_server.AIEngine') as ai:
            backend = MirrorBackend(resources={'camera': None, 'display': None, 'ai': None, 'tts': None, 'volume': None})
            camera.assert_not_called(); ai.assert_not_called()
            self.assertIsNone(backend.camera)
            self.assertIsNone(backend.tts)

    async def test_startup_closes_websocket_if_http_bind_fails(self):
        from backend.transport.websocket_server import WebSocketServerMixin
        class Service(WebSocketServerMixin): pass
        service = Service(); service.host = '127.0.0.1'; service.port = 8085
        from backend.config import Settings
        from backend.transport.access import AccessPolicy
        service.access = AccessPolicy(Settings('127.0.0.1', '127.0.0.1', '', ()))
        service.start_photo_http_server = AsyncMock(side_effect=OSError('port already used'))
        server = Mock(wait_closed=AsyncMock())
        with patch('backend.transport.websocket_server.websockets.serve', new=AsyncMock(return_value=server)):
            with self.assertRaises(OSError): await service.start_server()
        server.close.assert_called_once(); server.wait_closed.assert_awaited_once()

    async def test_console_cancel_leaves_no_blocked_executor_reader(self):
        import os
        from backend.app_main import console_input_loop
        read_fd, write_fd = os.pipe()
        reader = os.fdopen(read_fd)
        stop = asyncio.Event()
        with patch('backend.app_main.sys.stdin', wraps=reader) as stdin:
            stdin.isatty.return_value = True
            stdin.fileno.return_value = reader.fileno()
            task = asyncio.create_task(console_input_loop(Mock(), stop))
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        reader.close(); os.close(write_fd)
        self.assertTrue(task.cancelled())

    async def test_cache_quota_evicts_pairs_and_preserves_leased_audio(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('a.m4a', 'a.json', 'b.m4a', 'b.json'):
                (root/name).write_bytes(b'1234')
            policy = CachePolicy(root, ttl=1, max_bytes=4, suffixes=('.m4a', '.json'))
            policy.prune(protected=[root/'a.m4a'], paired=True)
            self.assertEqual({p.name for p in root.iterdir()}, {'a.m4a', 'a.json'})

    async def test_frontend_cannot_report_playback_state(self):
        from backend.transport.protocol import ProtocolError, validate_command
        with self.assertRaisesRegex(ProtocolError, 'unknown_action'):
            validate_command({'action': 'MEDIA_PLAYBACK', 'playback_id': 'p', 'state': 'paused'})

    async def test_sigterm_during_startup_cancels_start_and_releases_backend(self):
        import signal
        from backend.app_main import run_app
        args = SimpleNamespace(cam_index=0, mic_index=None, gain=None, threshold=None, vad_thresh=None,
                               provider=None, host='127.0.0.1', port=18085)
        handlers = {}
        backend = Mock(shutdown=AsyncMock())
        async def start():
            handlers[signal.SIGTERM]()
            await asyncio.Future()
        backend.start_server = AsyncMock(side_effect=start)
        loop = asyncio.get_running_loop()
        with patch('backend.app_main.MirrorBackend', return_value=backend), patch.object(
            loop, 'add_signal_handler', side_effect=lambda sig, fn: handlers.__setitem__(sig, fn)), patch.object(
            loop, 'remove_signal_handler'):
            await run_app(args)
        backend.shutdown.assert_awaited_once()

    async def test_snapshot_restores_job_and_discards_cancelled_presentation(self):
        from backend.controllers.request_session import RequestSession
        backend = Backend(); backend._request = RequestSession()
        backend._request.presentation = {'kind': 'story', 'text': 'Nội dung đã nhận', 'status': 'streaming'}
        self.assertEqual(backend.snapshot()['job']['presentation']['text'], 'Nội dung đã nhận')
        backend._request.cancelled.set()
        self.assertIsNone(backend.snapshot()['job']['presentation'])

    async def test_same_static_prompt_can_be_written_atomically_by_both_workers(self):
        with TemporaryDirectory() as folder:
            tts = TTSService(folder)
            self.addCleanup(tts.shutdown)
            text = 'Mình chưa chọn được bản phù hợp.'
            path = Path(tts._cache_path(text))
            barrier = threading.Barrier(2)
            paths = []
            audio = b'ID3' + b'X' * 2000
            replace = os.replace

            def replace_after_barrier(temporary, target):
                paths.append(temporary)
                barrier.wait(timeout=2)
                replace(temporary, target)

            with patch('backend.voice.tts_service.os.replace', side_effect=replace_after_barrier):
                await asyncio.gather(*(asyncio.to_thread(tts._store_cached_audio, path, audio) for _ in range(2)))
            self.assertEqual(len(set(paths)), 2)
            self.assertEqual(path.read_bytes(), audio)
            self.assertEqual(list(Path(folder).iterdir()), [path])

    async def test_local_stt_readiness_does_not_inherit_cloud_configuration(self):
        from backend.voice.stt_service import HybridSTT
        with patch('backend.voice.stt_service.get_local_stt', return_value=Mock(is_ready=False)), patch(
            'backend.voice.stt_service.HAS_GENAI', False):
            engine = HybridSTT(provider='local')
            self.assertFalse(engine.is_ready)
            self.assertEqual(engine.configured_sources(), [])

    async def test_one_cleanup_failure_does_not_leave_other_resources_open(self):
        class Service(LifecycleMixin): pass
        service = Service(); service._closing = False; service.photo_mode_active = True
        service._cancel_current_request = Mock(side_effect=RuntimeError('player unavailable'))
        service.cancel_photo_mode = AsyncMock(side_effect=PermissionError('disk unavailable'))
        service.stop_real_mic = Mock(); service.tts = Mock(); service.camera = Mock(); service.display = Mock()
        service.stop_server = AsyncMock()
        await service.shutdown()
        service.stop_real_mic.assert_called_once()
        service.tts.shutdown.assert_called_once()
        service.camera.release.assert_called_once()
        service.display.turn_on.assert_called_once()
        service.stop_server.assert_awaited_once()

    async def test_vad_preroll_does_not_duplicate_first_speech_frame(self):
        mic = AudioRecorder(enable_wakeword=False, device_index=0, enable_live_display=False)
        mic.is_running = True
        chunk = np.ones(1280, dtype=np.float32)
        mic._process_vad(chunk, .2, time.time())
        self.assertEqual(len(mic.speech_buffer), 1)
        self.assertEqual(len(mic.speech_buffer[0]), 1280)
        mic.stop()
