"""PC contract and Pi replica tests; no real devices, credentials or Internet."""
import asyncio
from datetime import date
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web, ClientSession, ClientTimeout
from aiohttp.test_utils import TestServer

from backend.services.dashboard_agent import DashboardAgent, DashboardSettings
from backend.services.dashboard_calendar import DashboardCalendar
from backend.services.system_monitor import SystemMonitor
from backend.services.telemetry import Metrics
from backend.services.photo_sharing import PhotoShareWorker, validate_r2


def source(title='Lịch mới', **flags):
    return {'id': 'personal', 'name': 'Cá nhân', 'color': '#06b6d4', 'enabled': True,
            'display': True, 'query': True, 'status': 'available',
            'ics': 'BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Mirror Test//EN\nBEGIN:VEVENT\n'
                   'UID:test\nDTSTART;TZID=Asia/Ho_Chi_Minh:20261122T090000\n'
                   'DTEND;TZID=Asia/Ho_Chi_Minh:20261122T100000\nRRULE:FREQ=DAILY;COUNT=2\n'
                   f'SUMMARY:{title}\nEND:VEVENT\nEND:VCALENDAR\n', **flags}


def bundle(revision=1, sources=None):
    return {'schema_version': 1, 'revision': revision, 'sources': [source()] if sources is None else sources}


class CalendarReplicaTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name, 'replica.json')
        self.service = DashboardCalendar(self.path)

    def answer(self, service=None):
        return (service or self.service).get_schedule_payload('ngày mai', date(2026, 11, 21))

    def test_update_is_immediately_used_by_voice_and_survives_restart(self):
        self.service.apply(bundle())
        result = self.answer()
        self.assertEqual(result['calendar_revision'], 1)
        self.assertIn('Lịch mới', result['response_text'])
        self.assertEqual(result['events'][0]['start_time'], '09:00')
        self.service.apply(bundle(2, [source('Lịch thay thế')]))
        self.assertIn('Lịch thay thế', self.answer()['response_text'])
        reloaded = DashboardCalendar(self.path)
        result = self.answer(reloaded)
        self.assertEqual(result['calendar_revision'], 2)
        self.assertEqual(result['status'], 'stale')
        self.assertIn('Lịch thay thế', result['response_text'])
        # Recurrence is expanded on the Pi, not flattened to a 30-day window.
        self.assertEqual(len(reloaded.get_events_for_date(date(2026, 11, 23))), 1)

    def test_invalid_or_older_bundle_never_replaces_good_data(self):
        self.service.apply(bundle(2))
        before = self.path.read_bytes()
        for bad in (bundle(1), bundle(2, [source('conflicting content')]),
                    bundle(3, [source(ics='not an ICS')]), bundle(3, [source(), source()]),
                    {**bundle(3), 'schema_version': True}, bundle(3, [source(enabled='yes')])):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, TypeError)):
                    self.service.apply(bad)
                self.assertEqual(self.service.revision, 2)
                self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(self.service.apply(bundle(2)))

    def test_atomic_write_failure_leaves_voice_and_revision_unchanged(self):
        self.service.apply(bundle())
        with patch('backend.services.dashboard_calendar.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.service.apply(bundle(2, [source('do not apply')]))
        self.assertEqual(self.service.revision, 1)
        self.assertIn('Lịch mới', self.answer()['response_text'])
        self.assertEqual(list(self.path.parent.glob('.dashboard-*')), [])

    def test_display_and_query_flags_are_independent_and_empty_bundle_clears(self):
        self.service.apply(bundle(sources=[source(query=False)]))
        self.assertEqual(self.answer()['count'], 0)
        with patch('backend.services.dashboard_calendar.local_now') as now:
            now.return_value.date.return_value = date(2026, 11, 21)
            overview = self.service.overview()
        self.assertGreater(len(overview['events']), 0)
        self.service.apply(bundle(2, []))
        self.assertEqual(self.answer()['count'], 0)

    def test_source_failure_does_not_claim_empty_calendar(self):
        self.service.apply(bundle(sources=[source(ics='', status='unavailable')]))
        result = self.answer()
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('Chưa lấy được', result['response_text'])


class AgentContractTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.calendar = DashboardCalendar(Path(self.temp.name, 'replica.json'))
        self.backend = SimpleNamespace(current_state=1, current_sub_state='idle', clients=set(),
                                       metrics=Metrics(), _sequence=0, _outboxes={}, _closing=False)
        self.requests = []
        self.reply = {'schema_version': 1, 'calendar_bundle': bundle()}

        async def exchange(request):
            self.assertEqual(request.headers['Authorization'], 'Bearer ' + 'x' * 32)
            self.requests.append(await request.json())
            return web.json_response(self.reply)
        app = web.Application()
        app.router.add_post('/api/v1/mirrors/exchange', exchange)
        self.server = TestServer(app)
        await self.server.start_server()
        self.addAsyncCleanup(self.server.close)
        self.agent = DashboardAgent(self.backend,
            DashboardSettings(str(self.server.make_url('')).rstrip('/'), 'x'*32, 'mirror-pi5'), self.calendar)

    async def test_server_receives_durable_ack_on_next_exchange_and_retry_is_safe(self):
        async with ClientSession(timeout=ClientTimeout(total=3)) as client:
            # Set authorization as the real run() session does.
            client.headers['Authorization'] = 'Bearer ' + 'x' * 32
            await self.agent.exchange(client)
            self.assertIsNone(self.requests[0]['calendar']['applied_revision'])
            await self.agent.exchange(client)
            ack = self.requests[1]['calendar']
            self.assertEqual(ack['applied_revision'], 1)
            self.assertEqual(ack['applied_sha256'], self.calendar.fingerprint(bundle()))
            self.assertEqual(self.requests[1]['sequence'], 2)
            self.assertNotIn('token', json.dumps(self.requests))
            self.reply = {'schema_version': 1, 'calendar_bundle': bundle(2, [source(ics='bad')])}
            with self.assertRaises(ValueError):
                await self.agent.exchange(client, force_calendar=True)
            self.assertEqual(self.calendar.revision, 1)
        outbox = Mock()
        self.backend._outboxes['display'] = outbox
        await self.agent.publish_overview()
        message = outbox.offer.call_args.args[0]
        self.assertEqual(message['action'], 'CALENDAR_SYNC')
        self.assertNotIn('request_id', message)

    async def test_calendar_checks_are_independent_of_telemetry_and_manual_refresh(self):
        async with ClientSession(headers={'Authorization': 'Bearer ' + 'x'*32}) as client:
            self.agent._client = client
            await self.agent.exchange(client)
            self.assertTrue(self.requests[-1]['calendar']['check_updates'])
            self.reply = {'schema_version': 1, 'calendar_bundle': bundle(2)}
            # Even an old server sending unsolicited data cannot update the cache early.
            await self.agent.exchange(client)
            self.assertFalse(self.requests[-1]['calendar']['check_updates'])
            self.assertEqual(self.calendar.revision, 1)
            # Voice-triggered refresh does not wait for the scheduled check.
            await self.agent.refresh_calendar()
            self.assertTrue(self.requests[-1]['calendar']['check_updates'])
            self.assertEqual(self.calendar.revision, 2)
            self.agent._last_calendar_check -= 61
            self.reply = {'schema_version': 1, 'calendar_bundle': None}
            await self.agent.exchange(client)
            self.assertTrue(self.requests[-1]['calendar']['check_updates'])
            self.assertEqual(self.calendar.revision, 2)
            await self.agent.exchange(client)
            self.assertFalse(self.requests[-1]['calendar']['check_updates'])

    async def test_manual_refresh_failure_preserves_cache_and_retries_next_check(self):
        async with ClientSession(headers={'Authorization': 'Bearer ' + 'x'*32}) as client:
            self.agent._client = client
            await self.agent.exchange(client)
            last_check = self.agent._last_calendar_check
            self.reply = {'schema_version': 1, 'calendar_bundle': bundle(2, [source(ics='bad')])}
            with self.assertRaises(ValueError):
                await self.agent.refresh_calendar()
            self.assertEqual(self.calendar.revision, 1)
            self.assertEqual(self.agent._last_calendar_check, last_check)

    async def test_oversized_response_is_rejected(self):
        self.reply = {'schema_version': 1, 'padding': 'x' * (2*1024*1024)}
        async with ClientSession() as client:
            client.headers['Authorization'] = 'Bearer ' + 'x' * 32
            with self.assertRaisesRegex(ValueError, 'response_too_large'):
                await self.agent.exchange(client)
        self.assertIsNone(self.calendar.revision)

    async def test_background_task_cancels_cleanly(self):
        task = asyncio.create_task(self.agent.run())
        await asyncio.sleep(.1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task


class SettingsAndMonitorTests(unittest.TestCase):
    def test_disabled_defaults_and_explicit_private_http(self):
        with patch.dict(os.environ, {'DASHBOARD_SERVER_URL': ''}):
            self.assertIsNone(DashboardSettings.from_env())
        env = {'DASHBOARD_SERVER_URL': 'http://100.64.0.1:8000', 'DASHBOARD_DEVICE_TOKEN': 'x'*32,
               'DASHBOARD_ALLOW_HTTP': 'false', 'DASHBOARD_SYNC_INTERVAL': '1',
               'DASHBOARD_CALENDAR_INTERVAL': '60'}
        with patch.dict(os.environ, env):
            with self.assertRaises(ValueError): DashboardSettings.from_env()
            os.environ['DASHBOARD_ALLOW_HTTP'] = 'true'
            self.assertEqual(DashboardSettings.from_env().interval, 1)
            self.assertEqual(DashboardSettings.from_env().calendar_interval, 60)

    def test_linux_metrics_have_units_and_missing_sensors_are_null(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'net').mkdir()
            (root/'self').mkdir()
            (root/'stat').write_text('cpu  100 0 100 800 0 0 0 0 0 0\n')
            (root/'meminfo').write_text('MemTotal: 1000 kB\nMemAvailable: 400 kB\nSwapTotal: 50 kB\nSwapFree: 40 kB\n')
            (root/'uptime').write_text('120.0 0\n')
            (root/'net/dev').write_text('header\nheader\n eth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n')
            (root/'self/status').write_text('VmRSS: 42 kB\n')
            monitor = SystemMonitor(root, root, root/'no-temperature')
            first = monitor.sample()
            self.assertIsNone(first['cpu_percent'])
            self.assertEqual(first['memory']['percent'], 60)
            self.assertEqual(first['backend_rss_bytes'], 42*1024)
            self.assertIsNone(first['temperature_c'])
            (root/'stat').write_text('cpu  150 0 100 850 0 0 0 0\n')
            self.assertEqual(monitor.sample()['cpu_percent'], 50)


class PhotoShareTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_failure_preserves_capture_and_queue_is_bounded(self):
        with patch('backend.services.photo_sharing.validate_r2'):
            backend = SimpleNamespace(_closing=False, _sequence=0, _outboxes={'display': Mock()})
            worker = PhotoShareWorker(backend)
        session = SimpleNamespace(session_id='photo-1', share_result=None, state='completed')
        backend._photo_session = session
        worker.upload = Mock(side_effect=OSError('no network'))
        self.assertTrue(worker.enqueue(session, 'unused'))
        self.assertFalse(worker.enqueue(session, 'unused'))
        task = asyncio.create_task(worker.run())
        await asyncio.wait_for(worker.queue.join(), 2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(session.state, 'completed')
        self.assertEqual(session.share_result['share_status'], 'failed')
        payload = backend._outboxes['display'].offer.call_args.args[0]
        self.assertEqual(payload['action'], 'PHOTO_SHARE_READY')
        self.assertNotIn('request_id', payload)

    def test_upload_is_private_standard_and_signed_for_900_seconds(self):
        with patch('backend.services.photo_sharing.validate_r2'):
            worker = PhotoShareWorker(None)
        worker.client = Mock()
        worker.client.generate_presigned_url.return_value = 'https://photos.example/object?signature=fake'
        with TemporaryDirectory() as folder, patch.dict(os.environ, {'R2_BUCKET': 'mirror-test'}):
            file = Path(folder, 'photo.jpg')
            file.write_bytes(b'local image')
            result = worker.upload(file)
        self.assertEqual(worker.client.generate_presigned_url.call_args.kwargs['ExpiresIn'], 900)
        upload = worker.client.put_object.call_args.kwargs
        self.assertEqual(upload['StorageClass'], 'STANDARD')
        self.assertNotIn('ACL', upload)
        self.assertTrue(upload['Key'].startswith('mirror-temporary/'))
        self.assertTrue(result['qr_url'].startswith('data:image/png;base64,'))


if __name__ == '__main__':
    unittest.main()
