"""
====================================================================
       DISPLAY MANAGER — ĐIỀU KHIỂN NGUỒN MÀN HÌNH 15.6 INCH
====================================================================
Quản lý bật / tắt đèn nền màn hình thực tế (Hardware Screen Power):
- State 0 (Ngủ / Standby):
    * Gửi lệnh ngắt tín hiệu HDMI (DPMS):
      - Trên Wayland Pi 5: 'wlopm --off *'
      - Trên X11 Pi: 'xset dpms force off'
    * Màn hình 15.6" tắt đèn nền đen tuyền hoàn toàn, hóa thành gương soi phẳng.
- State 1 (Thức / Active):
    * Gửi lệnh bật nguồn màn hình:
      - Trên Wayland Pi 5: 'wlopm --on *'
      - Trên X11 Pi: 'xset dpms force on'
    * Màn hình lập tức sáng lại ngay khi nghe "Hey mirror".
====================================================================
"""

import os
import subprocess
import sys
import time
import threading
from backend.utils.execution import budget, remaining, setting

class DisplayManager:
    """
    Quản lý chế độ tiết kiệm điện và bật/tắt đèn nền màn hình.
    """

    def __init__(self):
        self.is_screen_on = True

    def _set_power(self, enabled):
        if not hasattr(self, '_power_lock'):
            self._power_lock = threading.Lock()
        with budget(setting('DISPLAY_TIMEOUT', 5)):
            if not self._power_lock.acquire(timeout=remaining(5)):
                return False
            try:
                if os.name == 'nt':
                    return False
                for command in (["wlopm", "--on" if enabled else "--off", "*"],
                                ["xset", "dpms", "force", "on" if enabled else "off"],
                                ["vcgencmd", "display_power", "1" if enabled else "0"]):
                    try:
                        result = subprocess.run(command, capture_output=True, timeout=remaining(2))
                        if result.returncode == 0:
                            self.is_screen_on = enabled
                            return True
                    except (OSError, subprocess.SubprocessError):
                        continue
                return False
            finally:
                self._power_lock.release()

    def turn_off(self):
        return self._set_power(False)

    def turn_on(self):
        return self._set_power(True)

# Singleton
_display_manager_instance = None

def get_display_manager() -> DisplayManager:
    global _display_manager_instance
    if _display_manager_instance is None:
        _display_manager_instance = DisplayManager()
    return _display_manager_instance

