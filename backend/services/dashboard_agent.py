"""Outbound-only PC bridge; no new inbound port or remote shell commands."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

import aiohttp

from backend.paths import PROJECT_ROOT
from backend.services.dashboard_calendar import MAX_BUNDLE_BYTES
from backend.services.system_monitor import SystemMonitor
from backend.services.telemetry import Metrics
from backend.utils.execution import run_blocking


@dataclass(frozen=True)
class DashboardSettings:
    url: str
    token: str
    device_id: str
    interval: int = 1
    calendar_interval: int = 60

    @classmethod
    def from_env(cls):
        url = os.getenv('DASHBOARD_SERVER_URL', '').strip().rstrip('/')
        if not url:
            return None
        parsed = urlsplit(url)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or
                parsed.password or parsed.query or parsed.fragment):
            raise ValueError('Invalid DASHBOARD_SERVER_URL')
        # HTTP is opt-in for a private Tailscale connection / local development.
        if parsed.scheme == 'http' and os.getenv('DASHBOARD_ALLOW_HTTP', 'false').lower() != 'true':
            raise ValueError('Dashboard requires HTTPS or explicit DASHBOARD_ALLOW_HTTP=true')
        token = os.getenv('DASHBOARD_DEVICE_TOKEN', '')
        if len(token) < 32 or any(char.isspace() for char in token):
            raise ValueError('DASHBOARD_DEVICE_TOKEN requires >=32 non-whitespace characters')
        identity = os.getenv('DASHBOARD_DEVICE_ID', 'mirror-pi5')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', identity):
            raise ValueError('Invalid DASHBOARD_DEVICE_ID')
        interval = int(os.getenv('DASHBOARD_SYNC_INTERVAL', '1'))
        if not 1 <= interval <= 300:
            raise ValueError('DASHBOARD_SYNC_INTERVAL must be 1..300 seconds')
        calendar_interval = int(os.getenv('DASHBOARD_CALENDAR_INTERVAL', '60'))
        if not 5 <= calendar_interval <= 3600:
            raise ValueError('DASHBOARD_CALENDAR_INTERVAL must be 5..3600 seconds')
        return cls(url, token, identity, interval, calendar_interval)


class DashboardAgent:
    def __init__(self, backend, settings, calendar):
        self.backend, self.settings, self.calendar = backend, settings, calendar
        self.monitor = SystemMonitor(PROJECT_ROOT)
        self.boot_id = uuid4().hex  # backend instance, not the Linux boot id
        self.sequence = 0
        self.last_success = None
        self.last_error = None
        self._overview_key = None
        self._overview_time = 0
        self._exchange_lock = asyncio.Lock()
        self._client = None
        self._last_calendar_check = None
        self._fingerprint_revision = None
        self._fingerprint = None

    def report(self, system, check_calendar=True):
        self.sequence += 1
        if self.calendar.revision != self._fingerprint_revision:
            self._fingerprint = self.calendar.fingerprint(self.calendar.bundle) if self.calendar.bundle else None
            self._fingerprint_revision = self.calendar.revision
        return {'schema_version': 1, 'device_id': self.settings.device_id,
                'instance_id': self.boot_id, 'sequence': self.sequence,
                'sent_at': datetime.now(timezone.utc).isoformat(), 'system': system,
                'mirror': {'state': self.backend.current_state,
                           'sub_state': self.backend.current_sub_state,
                           'display_ws_clients': len(self.backend.clients),
                           'capabilities': Metrics.capabilities(self.backend),
                           'metrics': self.backend.metrics.summary()},
                'calendar': {'applied_revision': self.calendar.revision,
                             'applied_sha256': self._fingerprint,
                             'check_updates': check_calendar,
                             'last_error': self.last_error}}

    async def exchange(self, client, *, force_calendar=False):
        # Serialize sequence numbers, replica writes and manual/background exchanges.
        async with self._exchange_lock:
            check_calendar = (force_calendar or self._last_calendar_check is None or
                              time.monotonic() - self._last_calendar_check >= self.settings.calendar_interval)
            await self._exchange(client, check_calendar)

    async def _exchange(self, client, check_calendar):
        system = await run_blocking(self.monitor.sample, key='dashboard.sample', timeout=2)
        self.backend._system_snapshot = system
        async with client.post(self.settings.url + '/api/v1/mirrors/exchange',
                               json=self.report(system, check_calendar), allow_redirects=False) as response:
            if response.status != 200:
                raise ValueError('server_http_' + str(response.status))
            # Stream with a hard cap (also bounds chunked/decompressed responses).
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > MAX_BUNDLE_BYTES:
                    raise ValueError('response_too_large')
            data = json.loads(raw)
        if not isinstance(data, dict) or type(data.get('schema_version')) is not int or data['schema_version'] != 1:
            raise ValueError('invalid_server_schema')
        bundle = data.get('calendar_bundle')
        # Older servers may return a bundle on every heartbeat. Do not parse/apply
        # unsolicited calendar data between checks; servers should omit it entirely.
        if check_calendar:
            if bundle is not None:
                await run_blocking(self.calendar.apply, bundle, key='calendar.replica', timeout=8)
            self._last_calendar_check = time.monotonic()
        self.calendar.contact()
        self.last_error = None
        self.last_success = datetime.now(timezone.utc).isoformat()

    async def refresh_calendar(self):
        if self._client is None or self._client.closed:
            raise RuntimeError('dashboard_not_running')
        # Bound both waiting for an in-flight heartbeat and the forced exchange.
        async with asyncio.timeout(25):
            await self.exchange(self._client, force_calendar=True)
            await self.publish_overview()

    async def publish_overview(self):
        key = (self.calendar.revision, bool(self.calendar.last_contact and time.time() - self.calendar.last_contact <= 60))
        if key == self._overview_key and time.monotonic() - self._overview_time < 60:
            return
        overview = await run_blocking(self.calendar.overview, key='calendar.replica', timeout=4)
        self._overview_key, self._overview_time = key, time.monotonic()
        self.backend._dashboard_calendar = overview
        if overview is not None:
            # Background data must not acquire or retire a voice request_id.
            self.backend._sequence += 1
            payload = {'version': 1, 'seq': self.backend._sequence,
                       'action': 'CALENDAR_SYNC', 'calendar': overview}
            for outbox in list(self.backend._outboxes.values()):
                outbox.offer(payload)

    async def run(self):
        failures = 0
        timeout = aiohttp.ClientTimeout(total=12, connect=3, sock_read=8)
        headers = {'Authorization': 'Bearer ' + self.settings.token}
        async with aiohttp.ClientSession(headers=headers, timeout=timeout, trust_env=False) as client:
            self._client = client
            while not self.backend._closing:
                started = time.monotonic()
                try:
                    await self.exchange(client)
                    failures = 0
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    failures += 1
                    # Do not log feed contents, private URLs or credentials.
                    self.last_error = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r'[a-z0-9_]+', str(exc)) else type(exc).__name__
                    if failures == 1:
                        print('[Dashboard] Exchange failed: ' + self.last_error)
                try:
                    await self.publish_overview()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.last_error = 'calendar_overview_failed'
                delay = min(60, self.settings.interval * 2 ** min(max(failures - 1, 0), 6))
                await asyncio.sleep(max(0, delay - (time.monotonic() - started)))
