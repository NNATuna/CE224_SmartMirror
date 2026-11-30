"""BM-04..09 regressions: no real provider, camera, calendar or mixer I/O."""
import asyncio
import base64
from image_fixture import jpeg_bytes
from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from backend.ai.gemini_router import AIEngine
from backend.ai.intent_policy import fast_intent, validate_intent
from backend.controllers.action_dispatcher import ActionDispatcherMixin
from backend.services.calendar_service import CalendarService
from backend.services.photo_service import PhotoServiceMixin
from backend.services.weather_service import WeatherServiceMixin
from backend.services.image_search_service import ImageSearchServiceMixin
from backend.services.media_service import MediaServiceMixin
from backend.hardware.volume_control import VolumeControl
from backend.utils.dates import parse_target_date
from test_request_coordination import Backend


def calendar(*events):
    return 'BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//test//EN\n' + '\n'.join(
        'BEGIN:VEVENT\n' + text + '\nEND:VEVENT' for text in events) + '\nEND:VCALENDAR\n'


class IntentTests(unittest.IsolatedAsyncioTestCase):
    def engine(self):
        engine = AIEngine.__new__(AIEngine)
        engine.groq_api_key = ''
        engine.client = None
        return engine

    async def test_negation_unlock_and_near_matches(self):
        engine = self.engine()
        cases = [
            ('đừng bật đèn phòng khách', 'NONE', None),
            ('không tắt đèn phòng ngủ', 'NONE', None),
            ('bật đèn phòng khách', 'SMART_HOME', 'ON'),
            ('mở khóa cửa', 'SMART_HOME', 'UNLOCKED'),
            ('khóa cửa', 'SMART_HOME', 'LOCKED'),
            ('thời gian học ngày mai', 'GET_CALENDAR', None),
            ('ngày mai thứ mấy', 'GET_DATE', None),
            ('du lịch Đà Nẵng', 'NONE', None),
            ('quét nhà', 'NONE', None),
            ('camera là gì', 'NONE', None),
            ('mai có mưa không', 'SHOW_WEATHER', None),
            ('thời tiết ngày mai', 'SHOW_WEATHER', None),
            ('thời tiết Hà Nội', 'SHOW_WEATHER', None),
            ('nhiệt độ ở Hà Nội', 'SHOW_WEATHER', None),
            ('thời tiết ở TP.HCM', 'SHOW_WEATHER', None),
            ('thời tiết Hà Nội ngày mai thế nào?', 'SHOW_WEATHER', None),
            ('lịch trình hôm nay', 'GET_CALENDAR', None),
        ]
        for text, action, status in cases:
            with self.subTest(text=text):
                result = await engine.process_user_input(text)
                self.assertEqual(result['action'], action)
                if status: self.assertEqual(result['devices'][0]['status'], status)

    async def test_ambiguous_text_reaches_provider_and_invalid_json_cannot_execute(self):
        engine = self.engine()
        engine.groq_api_key = 'fake'
        engine._call_groq_nlu = Mock(return_value={'action': 'SYSTEM', 'state': '0'})
        result = await engine.process_user_input('du lịch Đà Nẵng')
        self.assertEqual(result['action'], 'NONE')
        engine._call_groq_nlu.assert_called_once()

    async def test_concept_question_explains_weather_without_retrieving_forecast(self):
        backend = Backend()
        backend.ai = self.engine()
        backend.get_weather_payload = AsyncMock()
        result = await backend.handle_user_prompt('Thời tiết là gì?')
        self.assertEqual(result['action'], 'NONE')
        self.assertIn('trạng thái của khí quyển', result['response_text'])
        backend.get_weather_payload.assert_not_awaited()
        self.assertTrue(any(m.get('response_text') == result['response_text'] for m in backend.messages))

    async def test_concept_questions_use_cloud_but_reject_data_lookup_intents(self):
        for question, wrong_action, explanation in (
            ('Ngày Phụ nữ Việt Nam là gì?', 'COUNTDOWN_HOLIDAY', 'Ngày này tôn vinh phụ nữ Việt Nam.'),
            ('Thời tiết là gì?', 'SHOW_WEATHER', 'Thời tiết là trạng thái khí quyển tại một nơi.'),
            ('Thời tiết khác khí hậu như thế nào?', 'SHOW_WEATHER', 'Thời tiết thay đổi trong thời gian ngắn.'),
            ('Thời tiết và khí hậu có gì khác nhau?', 'SHOW_WEATHER', 'Khí hậu mô tả điều kiện thời tiết dài hạn.'),
            ('Cho tôi biết lịch trình là gì?', 'GET_CALENDAR', 'Lịch trình là kế hoạch theo thời gian.'),
        ):
            with self.subTest(question=question):
                engine = self.engine()
                engine.groq_api_key = 'fake'
                engine.client = Mock()
                wrong_intent = {'action': wrong_action}
                if wrong_action == 'COUNTDOWN_HOLIDAY':
                    wrong_intent['holiday_id'] = 'phu_nu_viet_nam'
                engine._call_groq_nlu = Mock(return_value=wrong_intent)
                engine._call_gemini_nlu = Mock(return_value={'action': 'NONE', 'response_text': explanation})
                result = await engine.process_user_input(question)
                self.assertEqual(result, {'action': 'NONE', 'response_text': explanation})
                engine._call_groq_nlu.assert_called_once_with(question)
                engine._call_gemini_nlu.assert_called_once_with(question)

    def test_history_question_does_not_open_calendar(self):
        self.assertIsNone(fast_intent('Lịch sử Việt Nam là gì?'))

    async def test_open_questions_reach_llm_without_needing_topic_exceptions(self):
        for question in (
            'Ngày Phụ nữ Việt Nam là gì?',
            'Tết Trung Thu có ý nghĩa như thế nào?',
            'Thời tiết ảnh hưởng đến giao thông như thế nào?',
            'Trường xây dựng thời khóa biểu như thế nào?',
        ):
            with self.subTest(question=question):
                engine = self.engine()
                engine.groq_api_key = 'fake'
                explanation = {'action': 'NONE', 'response_text': 'Giải thích theo câu hỏi'}
                engine._call_groq_nlu = Mock(return_value=explanation)
                self.assertEqual(await engine.process_user_input(question), explanation)
                engine._call_groq_nlu.assert_called_once_with(question)

    async def test_holiday_date_and_countdown_share_the_local_calendar(self):
        backend = Backend()
        backend.ai = self.engine()
        with patch('backend.services.holiday_service.local_now', return_value=datetime(2026, 11, 25, 10)):
            anniversary = await backend.handle_user_prompt('Ngày Phụ nữ Việt Nam là ngày nào?')
            tết = await backend.handle_user_prompt('Tết năm sau là ngày bao nhiêu?')
            countdown = await backend.handle_user_prompt('Còn mấy ngày nữa đến Ngày Phụ nữ Việt Nam?')
        self.assertEqual((anniversary['action'], anniversary['target_date']), ('GET_DATE', '20/10/2027'))
        self.assertIn('20/10 hằng năm', anniversary['response_text'])
        self.assertNotIn('days_left', anniversary)
        self.assertEqual((tết['action'], tết['target_date']), ('GET_DATE', '06/02/2027'))
        self.assertEqual(countdown['action'], 'COUNTDOWN_HOLIDAY')
        self.assertEqual(countdown['target_date'], anniversary['target_date'])
        self.assertEqual(countdown['days_left'], 329)

    async def test_cloud_selects_holiday_but_backend_computes_the_result(self):
        backend = Backend()
        backend.ai = self.engine()
        backend.ai.groq_api_key = 'fake'
        backend.ai._call_groq_nlu = Mock(return_value={
            'action': 'COUNTDOWN_HOLIDAY', 'holiday_id': 'giang_sinh',
            'target_date': '10/12/2026', 'days_left': 5, 'response_text': 'Còn 5 ngày.',
        })
        with patch('backend.services.holiday_service.local_now', return_value=datetime(2026, 11, 25, 10)):
            result = await backend.handle_user_prompt('Mình sẽ phải đợi bao lâu mới đến Giáng Sinh?')
        self.assertEqual(result['target_date'], '25/12/2026')
        self.assertEqual(result['days_left'], 30)
        self.assertIn('30 ngày', result['response_text'])

    async def test_follow_up_preserves_action_and_location(self):
        engine = self.engine()
        result = await engine.process_user_input('thời tiết ở Hà Nội')
        self.assertEqual(result['query'], 'Hà Nội')
        follow = await engine.process_user_input('ngày mai thì sao')
        self.assertEqual(follow['action'], 'SHOW_WEATHER')
        self.assertEqual(follow['query'], 'Hà Nội')
        await engine.process_user_input('mở bài Lạc Trôi của Sơn Tùng')
        other = await engine.process_user_input('bài khác')
        self.assertEqual(other['action'], 'PLAY_MEDIA')
        self.assertEqual(other['artist'], 'Sơn Tùng')
        self.assertEqual(other['title'], '')

    def test_schema_rejects_missing_slots_and_wrong_types(self):
        invalid = [[], {'action': 'UNKNOWN'}, {'action': 'SYSTEM', 'state': True},
                   {'action': 'SYSTEM', 'volume': float('nan')}, {'action': 'SYSTEM', 'volume': 1.5},
                   {'action': 'SYSTEM', 'state': 0, 'volume': .5}, {'action': 'SMART_HOME'},
                   {'action': 'SMART_HOME', 'devices': [{'name': 'Đèn', 'status': []}]},
                   {'action': 'SEARCH', 'target': 'web_image'}, {'action': 'SEARCH', 'target': 'bad'},
                   {'action': 'TAKE_PHOTO', 'countdown': True}, {'action': 'PLAY_MEDIA', 'state': []},
                   {'action': 'NONE', 'response_text': {}}]
        for value in invalid:
            with self.subTest(value=value): self.assertIsNone(validate_intent(value))

    def test_relative_volume_is_a_delta(self):
        self.assertEqual(fast_intent('tăng âm lượng')['volume_delta'], .1)
        self.assertEqual(fast_intent('giảm âm lượng')['volume_delta'], -.1)
        self.assertEqual(fast_intent('đặt âm lượng 35%')['volume'], .35)
        self.assertIsNone(fast_intent('đặt âm lượng 135%'))


class CalendarTests(unittest.TestCase):
    def service(self, *events):
        return CalendarService(ical_text=calendar(*events))

    def test_alternate_weeks_count_and_monthly_interval(self):
        for rule, yes, no in (
            ('FREQ=WEEKLY;INTERVAL=2;COUNT=3', date(2026,11,16), date(2026,11,9)),
            ('FREQ=WEEKLY;COUNT=1', date(2026,11,2), date(2026,11,9)),
            ('FREQ=MONTHLY;INTERVAL=2;COUNT=3', date(2027,1,2), date(2026,12,2)),
        ):
            service = self.service(f'UID:a\nDTSTART;TZID=Asia/Ho_Chi_Minh:20261102T080000\nDTEND;TZID=Asia/Ho_Chi_Minh:20261102T090000\nRRULE:{rule}\nSUMMARY:Test')
            self.assertEqual(len(service.get_events_for_date(yes)), 1)
            self.assertEqual(service.get_events_for_date(no), [])

    def test_all_day_end_exclusive_and_utc_conversion(self):
        service = self.service('UID:a\nDTSTART;VALUE=DATE:20261118\nDTEND;VALUE=DATE:20261120\nSUMMARY:All day',
                               'UID:b\nDTSTART:20261117T183000Z\nDTEND:20261117T193000Z\nSUMMARY:UTC')
        events = service.get_events_for_date(date(2026,11,18))
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]['time'], 'Cả ngày')
        self.assertEqual(events[1]['start_time'], '01:30')
        self.assertEqual(service.get_events_for_date(date(2026,11,20)), [])

    def test_exdate_changed_and_cancelled_occurrences(self):
        base = 'UID:a\nDTSTART;TZID=Asia/Ho_Chi_Minh:20261116T080000\nDTEND;TZID=Asia/Ho_Chi_Minh:20261116T090000\nRRULE:FREQ=DAILY;COUNT=5\nEXDATE;TZID=Asia/Ho_Chi_Minh:20261117T080000\nSUMMARY:Original'
        moved = 'UID:a\nRECURRENCE-ID;TZID=Asia/Ho_Chi_Minh:20261118T080000\nDTSTART;TZID=Asia/Ho_Chi_Minh:20261118T100000\nDTEND;TZID=Asia/Ho_Chi_Minh:20261118T110000\nSUMMARY:Moved'
        cancelled = 'UID:a\nRECURRENCE-ID;TZID=Asia/Ho_Chi_Minh:20261119T080000\nDTSTART;TZID=Asia/Ho_Chi_Minh:20261119T080000\nDTEND;TZID=Asia/Ho_Chi_Minh:20261119T090000\nSTATUS:CANCELLED\nSUMMARY:Cancelled'
        service = self.service(base, moved, cancelled)
        self.assertEqual(service.get_events_for_date(date(2026,11,17)), [])
        self.assertEqual(service.get_events_for_date(date(2026,11,18))[0]['start_time'], '10:00')
        self.assertEqual(service.get_events_for_date(date(2026,11,19)), [])

    def test_overnight_ends_at_midnight_and_floating_timezone(self):
        service = self.service('UID:a\nDTSTART:20261118T230000\nDTEND:20261119T000000\nSUMMARY:Night',
                               'UID:b\nDTSTART;TZID=Asia/Ho_Chi_Minh:20261118T230000\nDTEND;TZID=Asia/Ho_Chi_Minh:20261119T010000\nSUMMARY:Overnight')
        self.assertEqual(len(service.get_events_for_date(date(2026,11,18))), 2)
        self.assertEqual([e['title'] for e in service.get_events_for_date(date(2026,11,19))], ['Overnight'])

    def test_next_week_date_and_invalid_date(self):
        self.assertEqual(parse_target_date('thứ sáu tuần sau', date(2026,11,18))[0], date(2026,11,27))
        self.assertEqual(parse_target_date('ngày mai thứ mấy', date(2026,11,18))[0], date(2026,11,19))
        self.assertEqual(parse_target_date('ngày 5/2/2027', date(2026,11,18))[0], date(2027,2,5))
        with self.assertRaises(ValueError): parse_target_date('ngày 31 tháng 2', date(2026,11,18))

    def test_offline_distinguishes_stale_and_unavailable(self):
        with TemporaryDirectory() as directory, patch.object(CalendarService, '_fetch_ical', side_effect=OSError('offline')):
            missing = CalendarService(ical_url='https://calendar.invalid/feed.ics', cache_file=str(Path(directory, 'missing.ics')))
            payload = missing.get_schedule_payload('hôm nay', date(2026,11,18))
            self.assertEqual(payload['status'], 'unavailable')
            self.assertNotIn('không có sự kiện', payload['response_text'])
            cache = Path(directory, 'cache.ics')
            cache.write_text(calendar('UID:a\nDTSTART;VALUE=DATE:20261118\nSUMMARY:Old'))
            stale = CalendarService(ical_url='https://calendar.invalid/feed.ics', cache_file=str(cache)).get_schedule_payload('hôm nay', date(2026,11,18))
            self.assertEqual(stale['status'], 'stale')
            self.assertIn('chưa cập nhật', stale['response_text'])

    def test_until_rdate_and_daylight_saving_timezone(self):
        service = self.service('UID:a\nDTSTART;TZID=America/New_York:20261025T090000\nDTEND;TZID=America/New_York:20261025T100000\nRRULE:FREQ=WEEKLY;UNTIL=20261101T235959Z\nRDATE;TZID=America/New_York:20261103T090000\nSUMMARY:DST')
        self.assertEqual(service.get_events_for_date(date(2026,10,25))[0]['start_time'], '20:00')
        self.assertEqual(service.get_events_for_date(date(2026,11,1))[0]['start_time'], '21:00')
        self.assertEqual(service.get_events_for_date(date(2026,11,3))[0]['start_time'], '21:00')
        self.assertEqual(service.get_events_for_date(date(2026,11,8)), [])


class MediaTruthTests(unittest.IsolatedAsyncioTestCase):
    def test_story_reports_token_limit_after_partial_output(self):
        engine = AIEngine.__new__(AIEngine)
        engine.client = Mock()
        engine.client.models.generate_content_stream.return_value = iter([
            Mock(text='Ngày xửa ngày xưa, có một chú thỏ', candidates=[]),
            Mock(text=None, candidates=[Mock(finish_reason='MAX_TOKENS')]),
        ])
        stream = engine.stream_response('kể một câu chuyện về chú thỏ')
        self.assertIn('chú thỏ', next(stream))
        with self.assertRaisesRegex(ValueError, 'output token limit'):
            next(stream)
        engine.client.models.generate_content_stream.assert_called_once()

    async def test_vision_without_provider_has_no_fake_labels(self):
        engine = AIEngine.__new__(AIEngine)
        engine.client = None
        result = await engine.analyze_vision_with_gemini('unused.jpg')
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['detections'], [])

    def test_weather_offline_and_missing_measurements_never_invent_temperature(self):
        weather = WeatherServiceMixin()
        weather.ai = None
        with patch('backend.services.weather_service.urllib.request.urlopen', side_effect=OSError('offline')):
            payload = weather._sync_weather_payload('thời tiết')
        self.assertEqual(payload['status'], 'unavailable')
        self.assertNotIn('27', payload['response_text'])
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"current": {}}'
        with patch('backend.services.weather_service.urllib.request.urlopen', return_value=response):
            self.assertEqual(weather._sync_weather_payload('thời tiết')['status'], 'unavailable')

    def test_image_search_failure_returns_none(self):
        service = ImageSearchServiceMixin()
        with patch('backend.services.image_search_service.urllib.request.urlopen', side_effect=OSError('offline')):
            self.assertIsNone(service.fetch_web_image('con trâu'))

    async def test_spoken_image_search_preserves_accents_in_requests_and_result(self):
        class ImageBackend(ActionDispatcherMixin, ImageSearchServiceMixin):
            pass

        backend = ImageBackend()
        backend.ai = None
        backend.broadcast = AsyncMock()
        opener = MagicMock()
        bing_result = b'<a class="iusc" m="{&quot;turl&quot;: &quot;https://example.com/image.jpg&quot;}">'
        with patch('backend.services.image_search_service.urllib.request.urlopen', opener), patch(
            'backend.services.image_search_service._verify_image_url', return_value=True
        ):
            for command, query, subject in (
                ('tìm ảnh sư tử', 'sư tử', 'sư tử'),
                ('  Vui lòng xem hình ảnh về con   hổ giúp tôi!  ', 'con hổ', 'hổ'),
                ('tìm ảnh Sư Tử', 'Sư Tử', 'Sư Tử'),
            ):
                with self.subTest(command=command):
                    opener.reset_mock()
                    opener.return_value.__enter__.return_value.read.side_effect = [
                        b'{}', b'{}', bing_result
                    ]
                    result = fast_intent(command)
                    self.assertEqual(result['query'], query)
                    await backend.dispatch_action(result, command)
                    wiki_params, _, bing_params = [
                        parse_qs(urlsplit(call.args[0].full_url).query) for call in opener.call_args_list
                    ]
                    self.assertEqual(wiki_params['titles'][0].casefold(), subject.casefold())
                    self.assertEqual(bing_params['q'], ['hình ảnh ' + subject])
                    self.assertEqual(bing_params['setlang'], ['vi'])
                    payload = backend.broadcast.await_args.args[0]
                    self.assertEqual(payload['query'], query)
                    self.assertEqual(payload['status'], 'available')

    def test_forecast_answers_requested_day_and_rejects_missing_future_data(self):
        weather = WeatherServiceMixin()
        weather._resolve_weather_location = Mock(return_value=(10., 106., 'Test'))
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({
            'current': {'temperature_2m': 31, 'relative_humidity_2m': 60, 'time': '2026-11-18T10:00'},
            'daily': {'time': ['2026-11-19'], 'temperature_2m_min': [21], 'temperature_2m_max': [26],
                      'precipitation_probability_max': [80]},
        }).encode()
        with patch('backend.services.weather_service.urllib.request.urlopen', return_value=response), patch(
            'backend.services.weather_service.local_now', return_value=datetime(2026,11,18,10)), patch(
            'backend.utils.dates.local_now', return_value=datetime(2026,11,18,10)):
            result = weather._sync_weather_payload('thời tiết ngày mai')
            self.assertEqual(result['status'], 'available')
            self.assertEqual(result['temperature_max'], 26)
            self.assertNotIn('31', result['response_text'])
            self.assertEqual(result['source'], 'open_meteo')
            self.assertTrue(result['fetched_at'])
            self.assertEqual(weather._sync_weather_payload('thời tiết ngày mốt')['status'], 'unavailable')

    async def test_provider_vision_percentages_are_discarded_and_errors_not_simulated(self):
        engine = AIEngine.__new__(AIEngine)
        engine.client = Mock()
        engine.client.models.generate_content.return_value.text = json.dumps({
            'detections': [{'label': 'Con trâu', 'confidence': '99%'}], 'summary': 'Có một con trâu.'})
        with TemporaryDirectory() as directory:
            image = Path(directory, 'test.jpg')
            image.write_bytes(b'fake')
            with patch.dict('sys.modules', {'cv2': Mock(imread=Mock(return_value=None))}):
                valid_response = engine.client.models.generate_content.return_value
                engine.client.models.generate_content.side_effect = [
                    Mock(text='{"detections": ['), valid_response,
                ]
                result = await engine.analyze_vision_with_gemini(str(image))
                self.assertEqual(result['detections'], [{'label': 'Con trâu'}])
                self.assertEqual(result['status'], 'available')
                calls = engine.client.models.generate_content.call_args_list
                self.assertEqual([call.kwargs['model'] for call in calls],
                                 ['gemini-3.5-flash-lite', 'gemini-3.5-flash'])
                config = calls[0].kwargs['config']
                self.assertEqual(config.response_json_schema['required'], ['detections', 'summary'])
                engine.client.models.generate_content.side_effect = RuntimeError('offline')
                failed = await engine.analyze_vision_with_gemini(str(image))
                self.assertEqual(failed['status'], 'unavailable')
                self.assertEqual(failed['detections'], [])

    def test_old_weather_is_marked_stale(self):
        weather = WeatherServiceMixin()
        weather._resolve_weather_location = Mock(return_value=(10., 106., 'Test'))
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"current":{"temperature_2m":25,"relative_humidity_2m":60,"time":"2026-11-17T08:00"}}'
        with patch('backend.services.weather_service.urllib.request.urlopen', return_value=response), patch(
            'backend.services.weather_service.local_now', return_value=datetime(2026,11,18,10)), patch(
            'backend.utils.dates.local_now', return_value=datetime(2026,11,18,10)):
            payload = weather._sync_weather_payload('thời tiết hôm nay')
        self.assertEqual(payload['status'], 'stale')
        self.assertIn('đã cũ', payload['response_text'])


class VolumeTests(unittest.TestCase):
    def test_relative_increase_and_decrease_are_read_back(self):
        control = VolumeControl()
        with patch('backend.hardware.volume_control.shutil.which', return_value='/usr/bin/wpctl'), patch.object(
            control, '_run', side_effect=['Volume: 0.40', '', '', 'Volume: 0.50']) as run:
            result = control.change(delta=.1)
        self.assertTrue(result['success'])
        self.assertEqual(result['volume'], .5)
        self.assertIn('0.5', run.call_args_list[1].args[0])
        with patch('backend.hardware.volume_control.shutil.which', return_value='/usr/bin/wpctl'), patch.object(
            control, '_run', side_effect=['Volume: 0.50', '', '', 'Volume: 0.40']):
            self.assertEqual(control.change(delta=-.1)['volume'], .4)

    def test_no_mixer_command_error_and_failed_readback(self):
        control = VolumeControl()
        with patch('backend.hardware.volume_control.shutil.which', return_value=None):
            self.assertFalse(control.change(delta=.1)['success'])
        with patch('backend.hardware.volume_control.shutil.which', return_value='wpctl'), patch.object(control, '_run', side_effect=OSError()):
            self.assertFalse(control.change(volume=.5)['success'])
        with patch('backend.hardware.volume_control.shutil.which', return_value='wpctl'), patch.object(control, '_run', side_effect=['Volume: 0.4', '', '', 'Volume: 0.4']):
            self.assertFalse(control.change(volume=.8)['success'])
    def test_pactl_fallback_and_unmute_readback(self):
        control = VolumeControl()
        with patch('backend.hardware.volume_control.shutil.which', side_effect=lambda name: '/usr/bin/pactl' if name == 'pactl' else None), patch.object(
            control, '_run', side_effect=['left: 40% right: 40%', '', '', 'left: 50% right: 50%', 'Mute: no']):
            self.assertTrue(control.change(delta=.1)['success'])
        with patch('backend.hardware.volume_control.shutil.which', return_value='wpctl'), patch.object(
            control, '_run', side_effect=['Volume: 0.4 [MUTED]', '', '', 'Volume: 0.5 [MUTED]']):
            self.assertFalse(control.change(delta=.1)['success'])


class PhotoBackend(Backend):
    def __init__(self):
        super().__init__()
        self.owner = object()
        self.other = object()
        self.clients = {self.owner, self.other}
        self._client_ids = {self.owner: 'owner', self.other: 'other'}
        self._photo_session = None
        self._photo_timeout_task = None
        self.camera = Mock()
        self.ai.is_api_active.return_value = False
        self._build_photo_payload = Mock(side_effect=lambda filename, data: {
            'action': 'PHOTO_CAPTURED', 'filename': filename, 'image_url': data})


class PhotoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Capture tests exercise local sharing regardless of the developer's .env.
        # R2 sharing has its own tests with an explicitly selected mode.
        sharing = patch.dict('os.environ', {'PHOTO_SHARE_MODE': 'local'})
        sharing.start()
        self.addCleanup(sharing.stop)
        self.backend = PhotoBackend()
        # One explicit capture owner; other clients can only view the result.
        self.backend.clients = {self.backend.owner}
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        patcher = patch('backend.services.photo_service.SCREENSHOT_DIR', self.directory.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        await self.backend.open_photo_preview()
        self.session = self.backend._photo_session
        self.owner_id = self.session.owner_id
        self.data_url = 'data:image/jpeg;base64,' + base64.b64encode(jpeg_bytes()).decode()

    async def asyncTearDown(self):
        await self.backend.cancel_photo_mode(speak=False)
        self.backend._cancel_current_request()
        await asyncio.sleep(0)

    async def send(self, action, **fields):
        await self.backend.handle_photo_message({'action': action, 'photo_session_id': self.session.session_id, **fields}, self.owner_id)

    async def ready(self):
        await self.send('PHOTO_PREVIEW_READY', success=True)
        await self.backend.start_photo_countdown()

    async def test_photo_state_stays_active_through_countdown_and_capture(self):
        self.assertEqual(self.session.state, 'opening')
        await self.ready()
        self.assertTrue(self.backend.photo_mode_active)
        self.assertEqual(self.session.state, 'counting_down')
        await self.send('PHOTO_CAPTURE_STARTED')
        self.assertEqual(self.session.state, 'capturing')
        self.assertTrue(self.backend.photo_mode_active)
        await self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url)
        self.assertEqual(self.session.state, 'completed')
        self.assertFalse(self.backend.photo_mode_active)
        saved = list(Path(self.directory.name).glob('photo_*.jpg'))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_bytes(), jpeg_bytes())
        self.assertEqual(self.backend.messages[-1]['action'], 'PHOTO_CAPTURED')
        self.assertEqual(self.backend.messages[-1]['photo_session_id'], self.session.session_id)

    async def test_r2_without_worker_preserves_capture_and_reports_share_failure(self):
        await self.ready()
        await self.send('PHOTO_CAPTURE_STARTED')
        with patch.dict('os.environ', {'PHOTO_SHARE_MODE': 'r2'}):
            await self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url)
        captured = [m for m in self.backend.messages if m['action'] == 'PHOTO_CAPTURED']
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]['share_status'], 'uploading')
        self.assertIsNone(captured[0]['photo_url'])
        shared = self.backend.messages[-1]
        self.assertEqual(shared['action'], 'PHOTO_SHARE_READY')
        self.assertEqual(shared['share_status'], 'failed')
        self.assertEqual(shared['photo_session_id'], self.session.session_id)
        self.assertEqual(self.session.state, 'completed')
        saved = Path(self.directory.name, captured[0]['filename'])
        self.assertEqual(saved.read_bytes(), jpeg_bytes())

    async def test_cancel_opening_preview_countdown_and_capture(self):
        for phase in ('opening', 'previewing', 'counting_down', 'capturing'):
            with self.subTest(phase=phase):
                if not self.backend.photo_mode_active:
                    await self.backend.open_photo_preview()
                    self.session = self.backend._photo_session
                if phase in ('previewing', 'counting_down', 'capturing'):
                    await self.send('PHOTO_PREVIEW_READY', success=True)
                if phase in ('counting_down', 'capturing'):
                    await self.backend.start_photo_countdown()
                if phase == 'capturing': await self.send('PHOTO_CAPTURE_STARTED')
                self.assertEqual(self.session.state, phase)
                await self.send('CANCEL_PHOTO')
                self.assertEqual(self.session.state, 'cancelled')
                await self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url)
                self.assertFalse(list(Path(self.directory.name).glob('photo_*.jpg')))

    async def test_other_client_and_obsolete_session_cannot_save_or_cancel(self):
        await self.ready()
        await self.backend.handle_photo_message({'action': 'CANCEL_PHOTO', 'photo_session_id': self.session.session_id}, 'other')
        await self.backend.handle_photo_message({'action': 'CANCEL_PHOTO', 'photo_session_id': 'old'}, self.owner_id)
        self.assertEqual(self.session.state, 'counting_down')
        await self.backend.handle_photo_message({'action': 'CLIENT_PHOTO_CAPTURED', 'photo_session_id': self.session.session_id,
                                                 'data_url': self.data_url}, 'other')
        self.assertFalse(list(Path(self.directory.name).glob('photo_*.jpg')))

    async def test_write_failure_does_not_acknowledge_success(self):
        await self.ready()
        await self.send('PHOTO_CAPTURE_STARTED')
        with patch('backend.services.photo_service.os.replace', side_effect=OSError('disk full')):
            await self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url)
        self.assertEqual(self.session.state, 'failed')
        self.assertFalse(any(m['action'] == 'PHOTO_CAPTURED' for m in self.backend.messages))
        self.assertEqual(self.backend.messages[-1]['action'], 'PHOTO_FAILED')
        self.assertFalse(list(Path(self.directory.name).iterdir()))

    async def test_duplicate_capture_saves_once_and_consecutive_sessions_have_unique_names(self):
        names = []
        for _ in range(2):
            await self.ready()
            await self.send('PHOTO_CAPTURE_STARTED')
            await self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url)
            names.append(self.backend.messages[-1]['filename'])
            await self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url)
            if len(names) == 1:
                await self.backend.open_photo_preview()
                self.session = self.backend._photo_session
        self.assertNotEqual(names[0], names[1])
        self.assertEqual(len(list(Path(self.directory.name).glob('*.jpg'))), 2)
        self.assertEqual(sum(m['action'] == 'PHOTO_CAPTURED' for m in self.backend.messages), 2)

    async def test_failed_preview_uses_backend_capture_once(self):
        await self.send('PHOTO_PREVIEW_READY', success=False)
        self.assertEqual(self.session.capture_source, 'backend')
        await self.backend.start_photo_countdown()
        self.backend.camera.capture_photo.return_value = {'success': True, 'data_url': self.data_url}
        await self.send('PHOTO_CAPTURE_STARTED')
        await self.send('TRIGGER_BACKEND_CAPTURE')
        await self.send('TRIGGER_BACKEND_CAPTURE')
        self.backend.camera.capture_photo.assert_called_once_with('photo', save=False)
        self.assertEqual(self.session.state, 'completed')

    async def test_vision_fallback_with_connected_client_never_reopens_frontend(self):
        from backend.controllers.request_session import RequestSession
        self.backend._request = RequestSession()
        self.backend.camera.capture_photo.return_value = {'success': False}
        await self.backend.search_camera_vision(backend_fallback=True)
        await self.backend.search_camera_vision(backend_fallback=True)
        self.backend.camera.capture_photo.assert_called_once_with('vision', save=False)
        self.assertFalse(any(m['action'] == 'SEARCH' for m in self.backend.messages))
        result = next(m for m in self.backend.messages if m['action'] == 'VISION_RESULT')
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['detections'], [])

    async def test_owner_disconnect_cancels_countdown(self):
        backend = self.backend
        await backend.cancel_photo_mode(speak=False)
        backend.clients = set()
        backend._client_ids = {}

        class Client:
            remote_address = ('127.0.0.1', 123)
            send = AsyncMock()
            def __aiter__(self):
                async def messages():
                    await backend.open_photo_preview()
                    session = backend._photo_session
                    yield json.dumps({'action': 'PHOTO_PREVIEW_READY', 'photo_session_id': session.session_id, 'success': True})
                    await backend.start_photo_countdown()
                return messages()
        await backend._handle_connection(Client())
        self.assertEqual(backend._photo_session.state, 'cancelled')
        self.assertFalse(backend.photo_mode_active)

    async def test_cancel_while_saving_discards_late_disk_write(self):
        import threading
        entered = threading.Event()
        release = threading.Event()
        write_finished = threading.Event()
        original = base64.b64decode
        def decode(*args, **kwargs):
            entered.set()
            release.wait(2)
            return original(*args, **kwargs)
        original_unlink = __import__('os').unlink
        def unlink(path):
            try:
                return original_unlink(path)
            finally:
                if str(path).endswith('.tmp'):
                    write_finished.set()
        await self.ready()
        await self.send('PHOTO_CAPTURE_STARTED')
        self.addCleanup(release.set)
        with patch('backend.transport.protocol.base64.b64decode', side_effect=decode), patch(
            'backend.services.photo_service.os.unlink', side_effect=unlink,
        ):
            saving = asyncio.create_task(self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url))
            self.assertTrue(await asyncio.to_thread(entered.wait, 2))
            self.assertEqual(self.session.state, 'saving')
            self.assertFalse(any(m['action'] == 'PHOTO_CAPTURED' for m in self.backend.messages))
            await self.backend.cancel_photo_mode(speak=False)
            with self.assertRaises(asyncio.CancelledError): await saving
            release.set()
            # Temporary file cleanup is the final step of the late worker.
            self.assertTrue(await asyncio.to_thread(write_finished.wait, 2))
        self.assertEqual(self.session.state, 'cancelled')
        self.assertFalse(list(Path(self.directory.name).glob('*.jpg')))
        self.assertFalse(any(m['action'] == 'PHOTO_CAPTURED' for m in self.backend.messages))

    async def test_photo_ownership_survives_new_spoken_request(self):
        from backend.controllers.request_session import RequestSession
        backend = self.backend
        old = RequestSession()
        old.cancelled.set()
        backend._request = old
        session_id = self.session.session_id
        class Client:
            remote_address = ('127.0.0.1', 123)
            send = AsyncMock()
            def __aiter__(self):
                async def messages():
                    # Use the connection's actual owner identity but an older spoken request.
                    backend._photo_session.owner_id = backend._client_ids[self]
                    yield json.dumps({'action': 'PHOTO_PREVIEW_READY', 'photo_session_id': session_id,
                                      'request_id': old.request_id, 'success': True})
                    self.state_after_ready = backend._photo_session.state
                return messages()
        client = Client()
        await backend._handle_connection(client)
        self.assertEqual(client.state_after_ready, 'previewing')

    async def test_old_photo_completion_cannot_stop_microphone_of_new_preview(self):
        completed = asyncio.Event()
        release = asyncio.Event()
        backend = self.backend
        backend.mic = Mock()
        async def record(payload):
            backend.messages.append(dict(payload))
            if payload.get('action') == 'PHOTO_STATE' and payload.get('photo_state') == 'completed':
                completed.set()
                await release.wait()
        backend.broadcast.side_effect = record
        await self.ready()
        await self.send('PHOTO_CAPTURE_STARTED')
        saving = asyncio.create_task(self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url))
        await asyncio.wait_for(completed.wait(), 2)
        await backend.open_photo_preview()
        new_timeout = backend._photo_timeout_task
        backend.mic.reset_mock()
        release.set()
        await saving
        backend.mic.stop_photo_mode.assert_not_called()
        self.assertIs(backend._photo_timeout_task, new_timeout)
        self.assertEqual(backend._photo_session.state, 'opening')


    async def test_low_disk_space_reports_failure_without_saved_photo(self):
        await self.ready()
        await self.send('PHOTO_CAPTURE_STARTED')
        with patch('shutil.disk_usage', return_value=Mock(free=0)):
            await self.send('CLIENT_PHOTO_CAPTURED', data_url=self.data_url)
        self.assertEqual(self.session.state, 'failed')
        self.assertFalse(any(m.get('action') == 'PHOTO_CAPTURED' for m in self.backend.messages))


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_router_result_and_negation_never_execute_device_action(self):
        backend = Backend()
        backend.update_smart_home = AsyncMock()
        for text, result in (
            ('bật đèn', {'action': 'SMART_HOME'}),
            ('đừng bật đèn', {'action': 'SMART_HOME', 'devices': [{'name': 'Đèn', 'status': 'ON'}]}),
            ('tắt màn hình', {'action': 'SYSTEM', 'state': '0'}),
        ):
            backend.ai.process_user_input = AsyncMock(return_value=result)
            actual = await backend.handle_user_prompt(text)
            self.assertEqual(actual['action'], 'NONE')
        backend.update_smart_home.assert_not_awaited()
        self.assertEqual(backend.current_state, 1)
        backend._cancel_current_request()

    async def test_volume_confirmation_depends_on_adapter_result(self):
        backend = Backend()
        backend.volume_control = Mock()
        backend.ai.process_user_input = AsyncMock(return_value={'action': 'SYSTEM', 'volume_delta': .1})
        for outcome in ({'success': False, 'error': 'mixer_failed'}, {'success': True, 'volume': .6}):
            backend.volume_control.change.return_value = outcome
            await backend.handle_user_prompt('tăng âm lượng')
            spoken = backend.tts.speak.call_args.args[0]
            if outcome['success']:
                self.assertIn('60 phần trăm', spoken)
            else:
                self.assertIn('Không thể xác nhận', spoken)
        backend._cancel_current_request()

    async def test_date_question_uses_requested_day_not_today(self):
        backend = Backend()
        backend.ai.process_user_input = AsyncMock(return_value={'action': 'GET_DATE'})
        with patch('backend.utils.dates.local_now', return_value=datetime(2026,11,18)):
            await backend.handle_user_prompt('ngày mai thứ mấy')
        spoken = backend.tts.speak.call_args.args[0]
        self.assertIn('19/11/2026', spoken)
        self.assertIn('Thứ Năm', spoken)
        backend._cancel_current_request()

    async def test_artist_only_follow_up_reaches_music_lookup(self):
        backend = Backend()
        backend.find_local_music_track = Mock(return_value={
            'title': 'Bài khác', 'artist': 'Sơn Tùng', 'audio_url': '/local.m4a'})
        backend.get_random_music_track = Mock()
        await MediaServiceMixin.play_media(backend, title='', artist='Sơn Tùng')
        backend.find_local_music_track.assert_called_once_with('', 'Sơn Tùng')
        backend.get_random_music_track.assert_not_called()
        backend._cancel_current_request()
