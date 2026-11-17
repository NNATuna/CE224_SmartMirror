"""LAN address discovery."""

import os
import socket


def get_lan_ip() -> str:
    """Tự động phát hiện địa chỉ IP mạng nội bộ (LAN) của máy tính / Raspberry Pi qua nhiều cơ chế"""
    # 1. Cho phép ghi đè cấu hình trong .env (ví dụ: MIRROR_LAN_IP=192.168.1.50)
    env_ip = os.getenv("MIRROR_LAN_IP")
    if env_ip and env_ip.strip():
        return env_ip.strip()

    # 2. Thử qua kết nối UDP Socket định tuyến mạng
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith('127.'):
            return ip
    except Exception:
        pass

    # 3. Thử qua lệnh hệ thống Linux 'hostname -I' (rất chuẩn trên Raspberry Pi OS / Ubuntu)
    try:
        import subprocess
        res = subprocess.run(['hostname', '-I'], capture_output=True, text=True, timeout=1.0)
        for ip in res.stdout.strip().split():
            if ip and not ip.startswith('127.') and '.' in ip:
                return ip
    except Exception:
        pass

    # 4. Thử qua hostname phân giải
    try:
        h_name = socket.gethostname()
        ip = socket.gethostbyname(h_name)
        if ip and not ip.startswith('127.'):
            return ip
    except Exception:
        pass

    return '127.0.0.1'

