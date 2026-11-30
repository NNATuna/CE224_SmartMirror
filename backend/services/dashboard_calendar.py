"""Versioned, durable calendar replica. The PC sends ICS, never feed URLs."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from datetime import timedelta

from backend.paths import DATA_DIR
from backend.services.calendar_service import CalendarService
from backend.utils.dates import local_now, mirror_timezone
from backend.utils.execution import check_budget

MAX_BUNDLE_BYTES = 2 * 1024 * 1024


class DashboardCalendar(CalendarService):
    def __init__(self, path=None):
        self.path = Path(path or DATA_DIR / 'calendar/dashboard-v1.json')
        self._lock = threading.RLock()
        self.tz = mirror_timezone()
        self.bundle = None
        self.services = []
        self.last_contact = 0
        self.last_fetch_time = 0
        self.status = 'unavailable'
        self.fallback = None
        try:
            raw = self.path.read_bytes()
            if len(raw) > MAX_BUNDLE_BYTES:
                raise ValueError('bundle_too_large')
            bundle = json.loads(raw)
            self.services = self._prepare(bundle)
            self.bundle = bundle
            self.last_fetch_time = self.path.stat().st_mtime
        except FileNotFoundError:
            pass
        except Exception:
            print('[Dashboard] Calendar replica invalid; awaiting valid server bundle')

    def _prepare(self, bundle):
        if not isinstance(bundle, dict) or type(bundle.get('schema_version')) is not int or bundle['schema_version'] != 1:
            raise ValueError('invalid_calendar_schema')
        revision = bundle.get('revision')
        if type(revision) is not int or revision < 1:
            raise ValueError('invalid_calendar_revision')
        sources = bundle.get('sources')
        if not isinstance(sources, list) or len(sources) > 16:
            raise ValueError('invalid_calendar_sources')
        prepared, ids = [], set()
        for source in sources:
            if not isinstance(source, dict):
                raise ValueError('invalid_calendar_source')
            identity = source.get('id', '')
            if not isinstance(identity, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', identity) or identity in ids:
                raise ValueError('invalid_calendar_id')
            ids.add(identity)
            if not isinstance(source.get('name'), str) or not 1 <= len(source['name']) <= 100:
                raise ValueError('invalid_calendar_name')
            if not isinstance(source.get('color'), str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', source['color']):
                raise ValueError('invalid_calendar_color')
            for key in ('enabled', 'display', 'query'):
                if type(source.get(key)) is not bool:
                    raise ValueError('invalid_calendar_flag')
            if source.get('status') not in ('available', 'stale', 'unavailable'):
                raise ValueError('invalid_calendar_status')
            text = source.get('ics')
            if not isinstance(text, str) or len(text.encode()) > 256 * 1024:
                raise ValueError('invalid_calendar_ics')
            service = CalendarService(ical_url='', ical_text=text) if text else None
            if service is None and source['status'] != 'unavailable':
                raise ValueError('missing_calendar_ics')
            prepared.append((dict(source), service))
        return prepared

    @property
    def revision(self):
        return self.bundle['revision'] if self.bundle else None

    @staticmethod
    def fingerprint(bundle):
        return hashlib.sha256(json.dumps(bundle, sort_keys=True, ensure_ascii=False,
                                         separators=(',', ':'), allow_nan=False).encode()).hexdigest()

    def apply(self, bundle):
        raw = json.dumps(bundle, ensure_ascii=False, allow_nan=False).encode()
        if len(raw) > MAX_BUNDLE_BYTES:
            raise ValueError('bundle_too_large')
        services = self._prepare(bundle)
        with self._lock:
            if self.bundle:
                if bundle['revision'] < self.revision:
                    raise ValueError('calendar_revision_rollback')
                if bundle['revision'] == self.revision:
                    if self.fingerprint(bundle) != self.fingerprint(self.bundle):
                        raise ValueError('calendar_revision_conflict')
                    self.last_contact = time.time()
                    return False
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix='.dashboard-', dir=self.path.parent)
            try:
                with os.fdopen(fd, 'wb') as file:
                    file.write(raw)
                    file.flush()
                    os.fsync(file.fileno())
                check_budget()
                os.replace(name, self.path)
                directory_fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
                self.bundle, self.services = json.loads(raw), services
                self.last_fetch_time = self.last_contact = time.time()
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        return True

    def contact(self):
        with self._lock:
            self.last_contact = time.time()

    def _events(self, day, purpose):
        events = []
        selected = [(source, service) for source, service in self.services
                    if source['enabled'] and source[purpose]]
        offline = not self.last_contact or time.time() - self.last_contact > 60
        states = [source['status'] for source, _ in selected]
        self.status = ('unavailable' if selected and not any(service for _, service in selected)
                       else 'stale' if offline or any(state != 'available' for state in states)
                       else 'available')
        for source, service in selected:
            if service:
                for event in service.get_events_for_date(day):
                    events.append({**event, 'calendar_id': source['id'],
                                   'calendar_name': source['name'], 'color': source['color']})
        return sorted(events, key=lambda event: (event['start_dt'], event['end_dt']))

    def get_events_for_date(self, target_date):
        with self._lock:
            return self._events(target_date, 'query')

    def get_schedule_payload(self, user_text, base_date=None):
        with self._lock:
            if self.bundle is None:
                if self.fallback is None:
                    self.fallback = CalendarService()
                return self.fallback.get_schedule_payload(user_text, base_date)
            result = super().get_schedule_payload(user_text, base_date)
            result.update(calendar_revision=self.revision, source='dashboard_calendar')
            return result

    def overview(self):
        with self._lock:
            if self.bundle is None:
                return None
            events, statuses = [], []
            today = local_now().date()
            for offset in range(7):
                day = today + timedelta(days=offset)
                items = self._events(day, 'display')
                statuses.append(self.status)
                for item in items:
                    events.append({key: value for key, value in item.items()
                                   if key not in ('start_dt', 'end_dt')})
                    events[-1].update(date=day.isoformat(), start=item['start_dt'].isoformat())
                if len(events) >= 12:
                    break
            return {'revision': self.revision, 'timezone': str(self.tz),
                    'status': 'unavailable' if 'unavailable' in statuses else 'stale' if 'stale' in statuses else 'available',
                    'events': events[:12]}
