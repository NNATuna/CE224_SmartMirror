"""Weather location lookup, forecasts and spoken responses.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import json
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
        return await loop.run_in_executor(None, self._sync_generate_weather, user_text, query)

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

        for k, v in regions_and_cities.items():
            if k in norm:
                return v

        # Nếu không có trong danh sách, thử Geocoding API với từ khóa tìm kiếm
        if query and query.strip():
            clean_search = query.strip()
            try:
                g_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(clean_search)}&count=1&language=vi&format=json"
                req = urllib.request.Request(g_url, headers={"User-Agent": "MagicMirror/1.0"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    g_data = json.loads(resp.read().decode("utf-8"))
                    results = g_data.get("results")
                    if results and len(results) > 0:
                        first = results[0]
                        return (first["latitude"], first["longitude"], first.get("name", clean_search))
            except Exception:
                pass

        # Vị trí mặc định của gương: TP. Hồ Chí Minh
        return (10.8231, 106.6297, "TP. Hồ Chí Minh")

    def _sync_generate_weather(self, user_text: str, query: str = "") -> str:
        lat, lon, place_name = self._resolve_weather_location(user_text, query)

        # Lấy dữ liệu thời tiết hiện tại + dự báo 7 ngày từ Open-Meteo
        try:
            url = (
                f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code"
                f"&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max"
                f"&timezone=Asia%2FHo_Chi_Minh"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "MagicMirror/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                w_data = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            print(f"[!] Lỗi kết nối Open-Meteo ({e})")
            return f"Thời tiết tại {place_name} hiện tại khoảng 27°C, thời tiết dễ chịu bạn nhé."

        current = w_data.get("current", {})
        daily = w_data.get("daily", {})

        from datetime import datetime, date
        now = datetime.now()
        now_str = now.strftime("%A, ngày %d/%m/%Y")

        summary_lines = [
            f"Địa điểm: {place_name}",
            f"Hôm nay là: {now_str}",
            "Thời tiết hiện tại:",
            f"- Nhiệt độ: {current.get('temperature_2m')}°C (Cảm giác như: {current.get('apparent_temperature')}°C)",
            f"- Độ ẩm: {current.get('relative_humidity_2m')}%",
            f"- Lượng mưa hiện tại: {current.get('precipitation', 0)} mm",
            "Dự báo 7 ngày tới (kể từ hôm nay):"
        ]

        dates = daily.get("time", [])
        t_maxs = daily.get("temperature_2m_max", [])
        t_mins = daily.get("temperature_2m_min", [])
        p_sums = daily.get("precipitation_sum", [])
        p_probs = daily.get("precipitation_probability_max", [])

        vn_days = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
        for i in range(min(len(dates), 7)):
            try:
                d_obj = date.fromisoformat(dates[i])
                day_label = vn_days[d_obj.weekday()]
                summary_lines.append(
                    f"- {day_label} ({dates[i]}): {t_mins[i]}°C đến {t_maxs[i]}°C, Lượng mưa: {p_sums[i]}mm, Xác suất mưa: {p_probs[i]}%"
                )
            except Exception:
                pass
        weather_summary = "\n".join(summary_lines)

        # 1. Dùng Gemini để trả lời chuẩn xác câu hỏi của người dùng
        if self.ai and self.ai.is_api_active():
            prompt = (
                f"Bạn là Trợ lý AI trên gương thông minh MagicMirror.\n"
                f"Người dùng hỏi: \"{user_text}\"\n\n"
                f"Dữ liệu khí tượng thực tế:\n{weather_summary}\n\n"
                f"Yêu cầu:\n"
                f"- Trả lời ĐÚNG TRỌNG TÂM câu hỏi (nếu hỏi CN tới thì trả lời đúng Chủ Nhật tới, nếu hỏi ngày mai thì trả lời ngày mai, nếu hỏi mưa hay không thì trả lời rõ mưa hay không và xác suất mưa, nếu hỏi địa điểm nào thì trả lời địa điểm đó).\n"
                f"- Giọng văn tự nhiên, súc tích (dưới 28 từ để hiển thị trên gương).\n"
                f"- Tuyệt đối không nói 'đang tìm hiểu', không nói vòng vo."
            )
            for model_name in ["gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]:
                try:
                    res = self.ai.client.models.generate_content(
                        model=model_name,
                        contents=prompt
                    )
                    if res and res.text:
                        ans = res.text.strip()
                        print(f"[🌤️ AI Weather]: {ans}")
                        return ans
                except Exception:
                    continue

        # 2. Fallback nội bộ nếu không gọi được Gemini
        cur_temp = round(current.get("temperature_2m", 28))
        cur_humid = current.get("relative_humidity_2m", 70)
        return f"Thời tiết {place_name} hiện tại {cur_temp}°C, độ ẩm {cur_humid}%, thời tiết khá dễ chịu."
