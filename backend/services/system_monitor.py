"""Small Linux /proc sampler. Unknown values are null, never fabricated zeros."""
from datetime import datetime, timezone
from pathlib import Path
import os
import shutil
import time


class SystemMonitor:
    def __init__(self, root, proc='/proc', thermal='/sys/class/thermal/thermal_zone0/temp'):
        self.root, self.proc, self.thermal = root, Path(proc), Path(thermal)
        self.previous_cpu = None
        self.previous_network = None

    def sample(self):
        result = {'observed_at': datetime.now(timezone.utc).isoformat(),
                  'cpu_percent': None, 'cpu_count': os.cpu_count(), 'load_average': None,
                  'memory': None, 'swap': None, 'disk': None, 'uptime_seconds': None,
                  'temperature_c': None, 'network': None, 'backend_rss_bytes': None}
        try:
            # guest times are already included in user/nice; do not count twice.
            times = [int(value) for value in (self.proc / 'stat').read_text().splitlines()[0].split()[1:9]]
            current = (sum(times), times[3] + times[4])
            if self.previous_cpu:
                total, idle = (current[i] - self.previous_cpu[i] for i in (0, 1))
                if total > 0:
                    result['cpu_percent'] = round(max(0, min(100, 100 * (1 - idle / total))), 2)
            self.previous_cpu = current
            result['load_average'] = list(os.getloadavg())
        except (OSError, ValueError, IndexError):
            pass
        try:
            memory = {line.split(':')[0]: int(line.split()[1]) * 1024
                      for line in (self.proc / 'meminfo').read_text().splitlines()}
            total, available = memory['MemTotal'], memory['MemAvailable']
            result['memory'] = {'total_bytes': total, 'available_bytes': available,
                                'used_bytes': total - available,
                                'percent': round(100 * (total - available) / total, 2) if total else None}
            total, free = memory['SwapTotal'], memory['SwapFree']
            result['swap'] = {'total_bytes': total, 'used_bytes': total - free}
        except (OSError, ValueError, KeyError):
            pass
        try:
            usage = shutil.disk_usage(self.root)
            result['disk'] = {'total_bytes': usage.total, 'used_bytes': usage.used, 'free_bytes': usage.free}
            result['uptime_seconds'] = float((self.proc / 'uptime').read_text().split()[0])
        except (OSError, ValueError, IndexError):
            pass
        try:
            result['temperature_c'] = float(self.thermal.read_text()) / 1000
        except (OSError, ValueError):
            pass
        try:
            for line in (self.proc / 'self/status').read_text().splitlines():
                if line.startswith('VmRSS:'):
                    result['backend_rss_bytes'] = int(line.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            pass
        try:
            rx, tx = 0, 0
            for line in (self.proc / 'net/dev').read_text().splitlines()[2:]:
                name, fields = line.split(':', 1)
                if name.strip() == 'lo':
                    continue
                values = fields.split()
                rx += int(values[0])
                tx += int(values[8])
            now = time.monotonic()
            network = {'rx_bytes': rx, 'tx_bytes': tx, 'rx_bytes_per_second': None, 'tx_bytes_per_second': None}
            if self.previous_network:
                before, old_rx, old_tx = self.previous_network
                elapsed = now - before
                if elapsed > 0 and rx >= old_rx and tx >= old_tx:
                    network.update(rx_bytes_per_second=round((rx - old_rx) / elapsed, 2),
                                   tx_bytes_per_second=round((tx - old_tx) / elapsed, 2))
            self.previous_network = now, rx, tx
            result['network'] = network
        except (OSError, ValueError, IndexError):
            pass
        return result
