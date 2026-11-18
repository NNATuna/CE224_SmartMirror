"""Weather location lookup, forecasts and spoken responses.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import json
import math
from backend.utils.dates import local_now, parse_target_date, mirror_timezone
from datetime import datetime
from backend.utils.execution import run_blocking, remaining, setting
import urllib.parse
import urllib.request

from backend.utils.text import _remove_vietnamese_accents


class WeatherServiceMixin:
    """Weather location lookup, forecasts and spoken responses."""

    async def generate_weather_response(self, user_text: str, query: str = "") -> str:
        """
        Tự động phân tích địa điểm, tra cứu dữ liệu khí tượng Open-Meteo thời gian thực
        (bao gồm cả hiện tại và dự báo 7 ngày tới) và sinh câu trả lời chính xác theo đúng câu hỏi.
        """
        loop = asyncio.get_running_loop()
        return await run_blocking(self._sync_generate_weather, user_text, query, key='weather', timeout=setting('WEATHER_TIMEOUT', 10))

    def _resolve_weather_location(self, text: str, query: str = ""):
        """Nhận diện địa điểm/vùng miền từ câu hỏi của người dùng"""
        combined = f"{query} {text}"
        norm = _remove_vietnamese_accents(combined)

        regions_and_cities = {
            # Vùng miền Việt Nam
            "mien trung": (16.0544, 108.2022, "Khu vực Miền Trung (Đà Nẵng)"),
            "trung bo": (16.0544, 108.2022, "Khu vực Miền Trung"),
            "bac trung bo": (18.6796, 105.6813, "Bắc Trung Bộ (Vinh)"),
            "nam trung bo": (12.2388, 109.1967, "Nam Trung Bộ (Nha Trang)"),
            "mien bac": (21.0285, 105.8542, "Khu vực Miền Bắc (Hà Nội)"),
            "bac bo": (21.0285, 105.8542, "Khu vực Miền Bắc"),
            "tay bac": (21.3256, 103.0219, "Tây Bắc"),
            "dong bac": (21.8493, 106.7584, "Đông Bắc"),
            "mien nam": (10.8231, 106.6297, "Khu vực Miền Nam (TP.HCM)"),
            "nam bo": (10.8231, 106.6297, "Khu vực Miền Nam"),
            "tay nguyen": (12.6667, 108.0500, "Khu vực Tây Nguyên (Buôn Ma Thuột)"),
            "mien tay": (10.0452, 105.7469, "Khu vực Miền Tây (Cần Thơ)"),
            "tay nam bo": (10.0452, 105.7469, "Khu vực Miền Tây"),
            # Các tỉnh thành và điểm du lịch nổi tiếng
            "ha noi": (21.0285, 105.8542, "Hà Nội"),
            "da nang": (16.0544, 108.2022, "Đà Nẵng"),
            "hai phong": (20.8449, 106.6881, "Hải Phòng"),
            "can tho": (10.0452, 105.7469, "Cần Thơ"),
            "quang ninh": (20.9500, 107.0833, "Quảng Ninh"),
            "ha long": (20.9500, 107.0833, "Hạ Long"),
            "da lat": (11.9404, 108.4583, "Đà Lạt"),
            "hue": (16.4637, 107.5909, "Huế"),
            "thua thien hue": (16.4637, 107.5909, "Huế"),
            "nha trang": (12.2388, 109.1967, "Nha Trang"),
            "vung tau": (10.3460, 107.0843, "Vũng Tàu"),
            "sapa": (22.3364, 103.8438, "Sa Pa"),
            "sa pa": (22.3364, 103.8438, "Sa Pa"),
            "phu quoc": (10.2241, 103.9716, "Phú Quốc"),
            "thanh hoa": (19.8067, 105.7852, "Thanh Hóa"),
            "nghe an": (18.6796, 105.6813, "Nghệ An"),
            "vinh": (18.6796, 105.6813, "Vinh"),
            "ha tinh": (18.3428, 105.9058, "Hà Tĩnh"),
            "quang binh": (17.4690, 106.6225, "Quảng Bình"),
            "dong hoi": (17.4690, 106.6225, "Đồng Hới"),
            "quang nam": (15.8801, 108.3380, "Quảng Nam"),
            "hoi an": (15.8801, 108.3380, "Hội An"),
            "quang ngai": (15.1205, 108.7923, "Quảng Ngãi"),
            "binh dinh": (13.7820, 109.2197, "Bình Định"),
            "quy nhon": (13.7820, 109.2197, "Quy Nhơn"),
            "phu yen": (13.0882, 109.3175, "Phú Yên"),
            "phan thiet": (10.9333, 108.1000, "Phan Thiết"),
            "mui ne": (10.9333, 108.1000, "Mũi Né"),
            "binh duong": (10.9804, 106.6519, "Bình Dương"),
            "dong nai": (10.9574, 106.8427, "Đồng Nai"),
            "tay ninh": (11.3100, 106.0983, "Tây Ninh"),
            "dak lak": (12.6667, 108.0500, "Đắk Lắk"),
            "buon ma thuot": (12.6667, 108.0500, "Buôn Ma Thuột"),
            "gia lai": (13.9833, 108.0000, "Gia Lai"),
            "ninh binh": (20.2506, 105.9745, "Ninh Bình"),
            "hai duong": (20.9372, 106.3145, "Hải Dương"),
            "hung yen": (20.6464, 106.0511, "Hưng Yên"),
            "bac ninh": (21.1861, 106.0763, "Bắc Ninh"),
            "bac giang": (21.2731, 106.1946, "Bắc Giang"),
            "thai nguyen": (21.5942, 105.8482, "Thái Nguyên"),
            "nam dinh": (20.4200, 106.1683, "Nam Định"),
            "thai binh": (20.4464, 106.3366, "Thái Bình"),
            "tam dao": (21.4589, 105.6444, "Tam Đảo"),
            "moc chau": (20.8419, 104.6467, "Mộc Châu"),
            "mai chau": (20.6589, 105.0833, "Mai Châu"),
            "ha giang": (22.8233, 104.9839, "Hà Giang"),
            "cao bang": (22.6667, 106.2500, "Cao Bằng"),
            "lang son": (21.8536, 106.7617, "Lạng Sơn"),
            "dien bien": (21.3833, 103.0167, "Điện Biên"),
            "an giang": (10.3833, 105.4167, "An Giang"),
            "kien giang": (10.0000, 105.0833, "Kiên Giang"),
            "rach gia": (10.0000, 105.0833, "Rạch Giá"),
            "ca mau": (9.1769, 105.1500, "Cà Mau"),
            "ho chi minh": (10.8231, 106.6297, "TP. Hồ Chí Minh"),
            "tphcm": (10.8231, 106.6297, "TP. Hồ Chí Minh"),
            "sai gon": (10.8231, 106.6297, "TP. Hồ Chí Minh")
        }

        for k, v in sorted(regions_and_cities.items(), key=lambda item: -len(item[0])):
            if k in norm:
                return v

        # Nếu không có trong danh sách, thử Geocoding API với từ khóa tìm kiếm
        if query and query.strip():
            clean_search = query.strip()
            try:
                g_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(clean_search)}&count=1&language=vi&format=json"
                req = urllib.request.Request(g_url, headers={"User-Agent": "MagicMirror/1.0"})
                with urllib.request.urlopen(req, timeout=remaining(4)) as resp:
                    g_data = json.loads(resp.read().decode("utf-8"))
                    results = g_data.get("results")
                    if results and len(results) > 0:
                        first = results[0]
                        return (first["latitude"], first["longitude"], first.get("name", clean_search))
            except Exception:
                pass

        if query and query.strip():
            raise LookupError('Location unavailable')
        # Vị trí mặc định của gương: TP. Hồ Chí Minh
        return (10.8231, 106.6297, "TP. Hồ Chí Minh")

    async def get_weather_payload(self, user_text, query=''):
        return await run_blocking(self._sync_weather_payload, user_text, query, key='weather', timeout=setting('WEATHER_TIMEOUT', 10))

    def _sync_generate_weather(self, user_text, query=''):
        return self._sync_weather_payload(user_text, query)['response_text']

    def _sync_weather_payload(self, user_text, query=''):
        payload = {'action': 'WEATHER_RESULT', 'status': 'unavailable', 'source': 'open_meteo',
                   'fetched_at': None, 'observed_at': None, 'response_text': 'Chưa lấy được dữ liệu thời tiết. Bạn thử lại sau nhé.'}
        try:
            lat, lon, place = self._resolve_weather_location(user_text, query)
            payload['location'] = place
            target, label = parse_target_date(user_text)
            payload['target_date'] = target.isoformat()
            url = (f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}'
                   '&current=temperature_2m,relative_humidity_2m,precipitation'
                   '&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max'
                   '&timezone=Asia%2FHo_Chi_Minh')
            request = urllib.request.Request(url, headers={'User-Agent': 'MagicMirror/1.0'})
            with urllib.request.urlopen(request, timeout=remaining(8)) as response:
                data = json.loads(response.read().decode('utf-8'))
            def number(value):
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError('Missing weather measurement')
                return value
            rain_question = 'mua' in _remove_vietnamese_accents(user_text.lower())
            stale = False
            if target == local_now().date() and not rain_question:
                current = data.get('current', {})
                temp = number(current.get('temperature_2m'))
                humidity = number(current.get('relative_humidity_2m'))
                observed = datetime.fromisoformat(current['time'])
                if observed.tzinfo is None:
                    observed = observed.replace(tzinfo=mirror_timezone())
                now = local_now()
                if now.tzinfo is None:
                    now = now.replace(tzinfo=mirror_timezone())
                age = (now - observed).total_seconds()
                if age < -3600:
                    raise ValueError('Future observation timestamp')
                stale = age > 7200
                payload.update(temperature=temp, humidity=humidity, observed_at=observed.isoformat())
                speech = f'Thời tiết {place} hiện tại {temp:g} độ C, độ ẩm {humidity:g} phần trăm.'
            else:
                daily = data.get('daily', {})
                index = daily.get('time', []).index(target.isoformat())
                low = number(daily['temperature_2m_min'][index])
                high = number(daily['temperature_2m_max'][index])
                rain = number(daily['precipitation_probability_max'][index])
                payload.update(temperature_min=low, temperature_max=high, precipitation_probability=rain,
                               observed_at=target.isoformat())
                speech = f'{label} tại {place}, nhiệt độ từ {low:g} đến {high:g} độ C, xác suất mưa {rain:g} phần trăm.'
            if stale:
                speech = 'Đây là dữ liệu thời tiết đã cũ. ' + speech
            payload.update(status='stale' if stale else 'available', fetched_at=local_now().isoformat(), response_text=speech)
        except Exception as exc:
            payload['error'] = type(exc).__name__
        return payload
