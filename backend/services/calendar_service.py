"""Calendar queries backed by RFC-aware parsing and recurrence expansion."""
import datetime
import hashlib
from pathlib import Path
from backend.config import ROOT
import os
import re
import threading
import time
import urllib.request
from typing import Optional
from backend.utils.dates import mirror_timezone, local_now, parse_target_date
from backend.utils.execution import remaining, check_budget

try:
    from icalendar import Calendar
    import recurring_ical_events
except ImportError:
    Calendar = None
    recurring_ical_events = None

CALENDAR_ICAL_URL = os.getenv('CALENDAR_ICAL_URL', '')
CACHE_FILE_PATH = None
CACHE_TTL_SECONDS = 1800
WEEKDAY_NAMES_VI = ['Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy', 'Chủ nhật']


class CalendarService:
    def __init__(self, ical_url=None, *, ical_text=None, cache_file=CACHE_FILE_PATH):
        self.ical_url = os.getenv('CALENDAR_ICAL_URL', '') if ical_url is None else ical_url
        if self.ical_url and not self.ical_url.startswith('https://'):
            raise ValueError('Calendar feed requires HTTPS')
        identity = hashlib.sha256(self.ical_url.encode()).hexdigest()[:16]
        self.cache_file = cache_file or str(ROOT / 'data' / 'calendar' / (identity + '.ics'))
        self.tz = mirror_timezone()
        self.cached_content = ''
        self.last_fetch_time = 0
        self.last_attempt = 0
        self.status = 'unavailable'
        self._query = None
        self._lock = threading.RLock()
        self._fixture = ical_text is not None
        if self._fixture:
            self._accept_content(ical_text)
        else:
            self._load_or_fetch()

    def _accept_content(self, content, fetched_at=None):
        if Calendar is None or recurring_ical_events is None:
            raise RuntimeError('Missing icalendar/recurring-ical-events')
        calendar = Calendar.from_ical(content)
        if calendar.name != 'VCALENDAR':
            raise ValueError('Expected VCALENDAR')
        # Floating times are local to the mirror unless the feed declares a zone.
        if not calendar.get('X-WR-TIMEZONE'):
            calendar.add('X-WR-TIMEZONE', str(self.tz))
        for event in calendar.walk('VEVENT'):
            if not event.get('DTSTART') and not event.get('RECURRENCE-ID'):
                raise ValueError('Event missing DTSTART')
            if event.errors:
                raise ValueError('Invalid calendar event')
        query = recurring_ical_events.of(calendar)
        check_budget()
        self._query = query
        self.cached_content = content
        self.last_fetch_time = fetched_at or time.time()
        self.status = 'available'

    def _fetch_ical(self):
        request = urllib.request.Request(self.ical_url, headers={'User-Agent': 'MagicMirror-CalendarService/1.0'})
        with urllib.request.urlopen(request, timeout=remaining(8)) as response:
            return response.read().decode('utf-8')

    def _load_or_fetch(self, force=False):
        if self._fixture or not self.ical_url:
            return
        with self._lock:
            now = time.time()
            if not force and self.last_attempt and now - self.last_attempt < (CACHE_TTL_SECONDS if self.status == 'available' else 30):
                return
            self.last_attempt = now
            try:
                self._accept_content(self._fetch_ical(), now)
                try:
                    Path(self.cache_file).parent.mkdir(parents=True, exist_ok=True)
                    with open(self.cache_file, 'w', encoding='utf-8') as file:
                        file.write(self.cached_content)
                except OSError:
                    pass
            except Exception as exc:
                if self._query is None:
                    try:
                        with open(self.cache_file, encoding='utf-8') as file:
                            self._accept_content(file.read(), os.path.getmtime(self.cache_file))
                    except Exception:
                        pass
                self.status = 'stale' if self._query is not None else 'unavailable'
                print(f'[Calendar] Refresh failed: {type(exc).__name__}; {self.status}')

    def _as_local(self, value):
        if isinstance(value, datetime.datetime):
            return value.replace(tzinfo=self.tz) if value.tzinfo is None else value.astimezone(self.tz)
        return datetime.datetime.combine(value, datetime.time.min, self.tz)

    def get_events_for_date(self, target_date):
        self._load_or_fetch()
        if self._query is None:
            return []
        day_start = datetime.datetime.combine(target_date, datetime.time.min, self.tz)
        day_end = day_start + datetime.timedelta(days=1)
        with self._lock:
            occurrences = self._query.between(day_start, day_end)
        matched = []
        for event in occurrences:
            if str(event.get('STATUS', '')).upper() == 'CANCELLED':
                continue
            start = event.decoded('DTSTART')
            all_day = not isinstance(start, datetime.datetime)
            end = event.decoded('DTEND', start + (datetime.timedelta(days=1) if all_day else datetime.timedelta()))
            start_dt, end_dt = self._as_local(start), self._as_local(end)
            # DTEND is exclusive, including for all-day and midnight-ending events.
            if start_dt >= day_end or end_dt < day_start or (end_dt == day_start and end_dt != start_dt):
                continue
            summary = str(event.get('SUMMARY', 'Lịch trình')).strip()
            code = re.search(r'^(.*?)\s*\(([^)]+)\)$', summary)
            start_str = '' if all_day else start_dt.strftime('%H:%M')
            end_str = '' if all_day else end_dt.strftime('%H:%M')
            matched.append({'raw_summary': summary, 'title': code.group(1).strip() if code else summary,
                            'code': code.group(2).strip() if code else '', 'location': str(event.get('LOCATION', '')),
                            'time': 'Cả ngày' if all_day else f'{start_str} - {end_str}',
                            'start_time': start_str, 'end_time': end_str, 'all_day': all_day,
                            'start_dt': start_dt, 'end_dt': end_dt, 'note': ''})
        return sorted(matched, key=lambda item: (item['start_dt'], item['end_dt']))

    parse_target_date = staticmethod(parse_target_date)

    def get_schedule_payload(self, user_text, base_date=None):
        try:
            target, label = self.parse_target_date(user_text, base_date)
        except ValueError:
            return {'action': 'GET_CALENDAR', 'status': 'invalid_date', 'events': [], 'count': 0,
                    'date_label': 'Ngày không hợp lệ', 'response_text': 'Ngày bạn yêu cầu không hợp lệ. Bạn kiểm tra lại nhé.'}
        try:
            events = self.get_events_for_date(target)
        except Exception as exc:
            print(f'[Calendar] Query failed: {type(exc).__name__}')
            events = []
            self.status = 'unavailable'
        date_label = f'{label} • {WEEKDAY_NAMES_VI[target.weekday()]} ({target:%d/%m/%Y})'
        if self.status == 'unavailable':
            speech = 'Chưa lấy được dữ liệu lịch. Tôi chưa thể xác nhận bạn có lịch hay không.'
        elif not events:
            speech = f'{date_label}, không có sự kiện trong dữ liệu lịch.'
        else:
            speech = f'{date_label}, có {len(events)} sự kiện. ' + '. '.join(
                f"{item['title']}, {item['time']}" + (f", tại {item['location']}" if item['location'] else '') for item in events) + '.'
        if self.status == 'stale':
            speech = 'Đây là dữ liệu lịch đã lưu, chưa cập nhật được. ' + speech
        widget = [{key: value for key, value in event.items() if key not in ('start_dt', 'end_dt')} for event in events]
        return {'action': 'GET_CALENDAR', 'status': self.status, 'source': 'icalendar',
                'fetched_at': datetime.datetime.fromtimestamp(self.last_fetch_time, self.tz).isoformat() if self.last_fetch_time else None,
                'date_label': date_label, 'target_date': target.isoformat(), 'count': len(widget),
                'events': widget, 'response_text': speech}


_calendar_service_instance = None
_calendar_lock = threading.Lock()


def get_calendar_service():
    global _calendar_service_instance
    with _calendar_lock:
        if _calendar_service_instance is None:
            if os.getenv('DASHBOARD_SERVER_URL', '').strip():
                from backend.services.dashboard_calendar import DashboardCalendar
                _calendar_service_instance = DashboardCalendar()
            else:
                _calendar_service_instance = CalendarService()
    return _calendar_service_instance
