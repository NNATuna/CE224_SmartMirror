"""Refresh commands and cached calendar queries, without real network or hardware."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from backend.ai.intent_policy import fast_intent, validate_intent
from backend.controllers.action_dispatcher import ActionDispatcherMixin


class RefreshIntentTests(unittest.TestCase):
    def test_refresh_variants_and_normal_queries(self):
        for text in ('Cập nhật lịch', 'làm mới lịch', 'đồng bộ lịch', 'tải lại lịch',
                     'Hãy cập nhật lịch giúp tôi', 'làm mới thời khóa biểu', 'cập nhật lịch mới nhất'):
            with self.subTest(text=text):
                result = fast_intent(text)
                self.assertEqual(result['action'], 'REFRESH_CALENDAR')
                self.assertIsNotNone(validate_intent(result, text))
        self.assertEqual(fast_intent('lịch hôm nay')['action'], 'GET_CALENDAR')
        self.assertEqual(fast_intent('không cập nhật lịch')['action'], 'NONE')
        self.assertIsNone(validate_intent({'action': 'REFRESH_CALENDAR'}, 'không cập nhật lịch'))


class RefreshDispatchTests(unittest.IsolatedAsyncioTestCase):
    def backend(self):
        return SimpleNamespace(_dashboard_agent=SimpleNamespace(refresh_calendar=AsyncMock()),
                               _ensure_current_request=Mock(), ai_speak=AsyncMock(),
                               broadcast=AsyncMock(), tts=None)

    async def test_manual_refresh_confirms_only_after_success_and_reports_errors(self):
        backend = self.backend()
        result = await ActionDispatcherMixin.dispatch_action(backend, {'action': 'REFRESH_CALENDAR'})
        self.assertTrue(result['success'])
        backend._dashboard_agent.refresh_calendar.assert_awaited_once()
        backend._dashboard_agent.refresh_calendar.side_effect = TimeoutError()
        result = await ActionDispatcherMixin.dispatch_action(backend, {'action': 'REFRESH_CALENDAR'})
        self.assertFalse(result['success'])
        self.assertIn('đã lưu', result['response_text'])
        backend._dashboard_agent = None
        result = await ActionDispatcherMixin.dispatch_action(backend, {'action': 'REFRESH_CALENDAR'})
        self.assertFalse(result['success'])

    async def test_normal_query_never_requests_dashboard_refresh(self):
        backend = self.backend()
        service = Mock()
        service.get_schedule_payload.return_value = {'action': 'GET_CALENDAR', 'events': [],
                                                     'count': 0, 'response_text': 'Lịch đã lưu'}
        with patch('backend.controllers.action_dispatcher.get_calendar_service', return_value=service):
            await ActionDispatcherMixin.dispatch_action(backend, {'action': 'GET_CALENDAR'}, 'lịch hôm nay')
        backend._dashboard_agent.refresh_calendar.assert_not_awaited()
        service.get_schedule_payload.assert_called_once_with('lịch hôm nay')
