"""Explicit simulation or allowlisted JSON device adapter with readback."""
import json
import os
import urllib.request
from typing import Protocol
from backend.utils.execution import remaining, check_budget

class DeviceAdapter(Protocol):
    def apply(self, devices: list) -> dict: ...

class SimulatedDevices:
    def apply(self, devices):
        return {'status': 'simulated', 'source': 'simulation', 'devices': devices,
                'response_text': 'Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật.'}

class HTTPDevices:
    """Configured names only. POST {status}, then GET {status} for confirmation."""
    def __init__(self, registry, opener=urllib.request.urlopen):
        self.registry, self.opener = registry, opener

    def apply(self, devices):
        results = []
        for device in devices:
            name, desired = device['name'], device['status']
            actual = 'UNKNOWN'
            status = 'unavailable'
            config = self.registry.get(name)
            try:
                if not config or desired not in config.get('allowed_states', []):
                    raise ValueError('Unconfigured device or state')
                url = config['url']
                if not url.startswith(('http://', 'https://')):
                    raise ValueError('Unsupported device URL')
                headers = {'Content-Type': 'application/json'}
                token = os.getenv(config.get('token_env', ''), '')
                if token: headers['Authorization'] = 'Bearer ' + token
                command = urllib.request.Request(url, data=json.dumps({'status': desired}).encode(), headers=headers, method='POST')
                check_budget()
                with self.opener(command, timeout=remaining(2)) as response:
                    if response.status not in (200, 202, 204): raise ValueError('Command rejected')
                check_budget()
                with self.opener(urllib.request.Request(url, headers=headers), timeout=remaining(2)) as response:
                    observed = json.loads(response.read(65537))
                actual = observed.get('status', 'UNKNOWN')
                if not isinstance(actual, str) or len(actual) > 32: actual = 'UNKNOWN'
                status = 'confirmed' if actual == desired else 'mismatch'
            except Exception:
                pass
            results.append({'name': name, 'status': actual, 'desired_status': desired, 'result': status})
        success = bool(results) and all(item['result'] == 'confirmed' for item in results)
        return {'status': 'confirmed' if success else 'unavailable', 'source': 'http_device', 'devices': results,
                'response_text': 'Thiết bị đã xác nhận trạng thái yêu cầu.' if success else 'Chưa xác nhận được trạng thái yêu cầu trên tất cả thiết bị.'}

def create_adapter():
    mode = os.getenv('SMART_HOME_MODE', 'simulated')
    if mode == 'simulated': return SimulatedDevices()
    if mode != 'http': raise ValueError('SMART_HOME_MODE must be simulated or http')
    with open(os.environ['SMART_HOME_CONFIG'], encoding='utf-8') as file:
        registry = json.load(file)
    if not isinstance(registry, dict): raise ValueError('Invalid smart home registry')
    return HTTPDevices(registry)
