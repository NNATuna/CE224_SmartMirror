"""
====================================================================
      AI ENGINE & NLU ROUTER (GOOGLE GEMINI 3.8 FLASH API)
====================================================================
Module trí tuệ nhân tạo trung tâm:
1. NLU Router:
   - Tiếp nhận câu nói/văn bản từ người dùng.
   - Gửi yêu cầu tới Google Gemini 3.8 Flash API để phân tích ý định (Intent Classification).
   - Tự động phân loại chính xác thành 1 trong 10 ACTION theo NLU Router Layout:
       • NONE        : Hội thoại AI thông thường -> Bong bóng Bubble
       • TAKE_PHOTO  : Yêu cầu chụp ảnh -> Đếm ngược 3s + Chụp webcam
       • SEARCH (img): Tìm kiếm hình ảnh -> Popup ảnh web
       • SEARCH (cam): Quét thị giác camera -> Phân tích vật thể
       • PLAY_MEDIA  : Yêu cầu phát nhạc -> Trình phát mini
       • SMART_HOME  : Điều khiển nhà thông minh -> Trạng thái thiết bị
       • SYSTEM      : Đi ngủ (state 0), Thức dậy (state 1), Âm lượng
       • GET_TIME / GET_DATE / SHOW_WEATHER / GET_CALENDAR
2. Vision AI:
   - Gửi khung hình webcam chụp được tới Gemini 3.8 Flash Vision
     để nhận diện đồ vật thật và tạo nhãn nhãn đối tượng (Vision Tags).
3. Fallback NLU Thông Minh:
   - Khi chưa cấu hình GEMINI_API_KEY, hệ thống tự động kích hoạt
     bộ phân tích cục bộ để test mượt mà mọi lệnh mà không bị gián đoạn.
====================================================================
"""

import asyncio
from backend.ai.intent_policy import fast_intent, validate_intent, safe_reply
from backend.controllers.request_session import current_request
from backend.utils.dates import local_now
from backend.utils.execution import budget, remaining, check_budget, run_blocking, setting, sdk_http_options, retryable
from datetime import datetime, date
import json
import os
import re
import sys
from typing import Dict, Any, Optional, List

import warnings
warnings.filterwarnings("ignore")

# Đảm bảo UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Thư viện HTTP Requests (dành cho Groq LPU Fast-NLU API)
try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

# Thư viện Google GenAI SDK (phiên bản chuẩn mới)
try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

NLU_SYSTEM_INSTRUCTION = """
Bạn là hệ thống trí tuệ nhân tạo NLU Router điều khiển Gương thông minh MagicMirror (Smart Mirror).
Người dùng sẽ nói hoặc gửi câu lệnh bằng tiếng Việt. Nhiệm vụ của bạn là:
1. Phân loại ý định của người dùng vào ĐÚNG 1 trong 10 ACTION sau:
   - NONE: Hội thoại thông thường, trò chuyện, hỏi đáp kiến thức chung, chào hỏi, chúc ngày mới.
   - TAKE_PHOTO: Người dùng bảo chụp ảnh, chụp hình, chụp selfie, chụp ảnh cho tôi, mở camera, bật camera, mở máy ảnh, soi gương.
   - SEARCH:
       * target = "web_image": Người dùng muốn xem ảnh hoặc tìm hiểu về một con vật, đồ vật, thực thể, danh lam, hoa lá, nhân vật, vũ trụ... (ví dụ: "cho tôi xem ảnh con trâu", "tìm ảnh loài chó", "tháp eiffel", "con voi", "hoa sen").
         ĐẶC BIỆT: Khi target = "web_image", bạn PHẢI cung cấp đầy đủ thông tin tri thức về thực thể:
         - entity_name: Tên thực thể chuẩn tiếng Việt viết hoa đẹp (ví dụ: "Con Trâu (Trâu Nước)", "Loài Chó (Chó Nhà)", "Tháp Eiffel").
         - english_keyword: Từ khóa tiếng Anh chuẩn xác để tìm ảnh chất lượng cao trên CDN quốc tế (ví dụ: "water buffalo", "dog breeds", "eiffel tower paris", "asian elephant", "lotus flower").
         - scientific_name: Tên khoa học hoặc danh mục phân loại/địa danh (ví dụ: "Bubalus bubalis • Động vật có vú", "Canis lupus familiaris", "La Tour Eiffel • Paris, Pháp").
         - summary: Đoạn văn 2-3 câu súc tích, giàu kiến thức, hấp dẫn về đặc điểm, nguồn gốc hoặc giá trị văn hóa để hiển thị thẻ tri thức trên gương.
         - facts: Mảng 2-3 thông tin thú vị/thông số nổi bật (ví dụ: ["Sức kéo dẻo dai, 'đầu cơ nghiệp' nhà nông", "Thích đầm bùn để giải nhiệt", "Biểu tượng con giáp thứ 2"]).
       * target = "camera": Người dùng yêu cầu nhận diện vật thể trước gương (ví dụ: "Xem đây là cái gì", "quét camera", "nhìn vật này").
   - PLAY_MEDIA: Bật nhạc, phát bài hát, nghe nhạc hoặc tắt/dừng nhạc (ví dụ: "Bật bài Nơi này có anh", "tắt nhạc đi", "dừng phát nhạc").
       * Khi bật nhạc: state = "playing", title = tên bài hát, artist = ca sĩ (nếu có).
       * Khi tắt/dừng nhạc: state = "paused" hoặc "stopped".
   - SMART_HOME: Bật/tắt đèn, máy lạnh, khóa cửa phòng (ví dụ: "Bật đèn phòng khách", "tắt điều hòa", "khóa cửa").
   - SYSTEM:
       * Đi ngủ, tắt màn hình, tắt gương -> state = 0
       * Thức dậy, bật màn hình, mở gương -> state = 1
       * Tăng/giảm âm lượng -> volume = 0.0 đến 1.0
   - SHOW_WEATHER: Hỏi thời tiết hiện tại hoặc dự báo. Trích xuất tên thành phố vào 'query' (mặc định 'TP. Hồ Chí Minh').
   - GET_TIME: Hỏi bây giờ là mấy giờ.
   - GET_DATE: Hỏi hôm nay là ngày mấy, thứ mấy.
   - REFRESH_CALENDAR: Yêu cầu cập nhật, làm mới, tải lại hoặc đồng bộ lịch từ máy chủ. Không dùng cho câu hỏi xem lịch thông thường.
   - GET_CALENDAR: Hỏi lịch làm việc, sự kiện, thời khóa biểu, lịch học hôm nay hoặc ngày bất kỳ (ví dụ: "lịch trình hôm nay", "ngày mai có học gì không", "thứ sáu có lịch gì"). Trích xuất ngày hoặc cụm thời gian vào 'query' (ví dụ: 'hôm nay', 'ngày mai', 'thứ sáu', 'ngày 10/10').

2. QUY TẮC PHẢN HỒI RESPONSE_TEXT (TỐI ƯU HÓA HỘI THOẠI & GIỌNG ĐỌC TTS):
   - PHONG CÁCH HỘI THOẠI TỰ NHIÊN: Sử dụng văn phong giao tiếp khẩu ngữ đời thường, tự nhiên, thân thiện và ấm áp như một người bạn thực thụ, tránh văn phong sách vở cứng nhắc.
   - ĐỘ DÀI TỐI ƯU CHO TTS: Trả lời trong 1 đến 2 câu ngắn gọn, súc tích (khoảng 15 - 30 từ). Tránh các câu phức kéo dài gây khó nghe khi phát âm thanh qua loa.
   - TUYỆT ĐỐI KHÔNG DÙNG KÝ HIỆU & MARKDOWN TRONG RESPONSE_TEXT: Không dùng dấu hoa thị (*), gạch đầu dòng (-), codeblock, emoji phức tạp, công thức toán LaTeX hay bảng biểu trong response_text vì sẽ làm lỗi giọng đọc TTS.
   - CHUẨN HÓA ĐƠN VỊ VÀ TỪ VIẾT TẮT DỄ ĐỌC: Viết dạng từ ngữ dễ phát âm tự nhiên (ví dụ viết "độ C", "phần trăm", "ki-lô-mét", "giờ", "phút" thay vì ký hiệu viết tắt).
   - TUYỆT ĐỐI KHÔNG BAO GIỜ nói "Đang tìm hiểu...", "Đang tra cứu...", "Để tôi kiểm tra...", "Chờ một chút...", "Đang cập nhật..." vì đây là màn hình gương thông minh hiển thị kết quả ngay, không có bước tra cứu sau đó.
   - Nếu là câu hỏi kiến thức bạn biết: Trả lời NGAY LẬP TỨC câu trả lời chính xác, ngắn gọn, súc tích (15 đến 30 từ).
   - Nếu là câu hỏi bạn KHÔNG BIẾT hoặc thông tin thời gian thực bạn không có dữ liệu (như giá vàng hôm nay, vé số, tỷ số bóng đá trực tiếp, sự kiện đang diễn ra): Trả lời dứt khoát rằng bạn chưa có thông tin thời gian thực về vấn đề này. Tuyệt đối không hứa hẹn sẽ tìm hiểu.
   - Với SHOW_WEATHER, GET_TIME, GET_DATE, GET_CALENDAR: Hệ thống gương đã có module widget chuyên dụng hiển thị ở các góc, response_text chỉ cần 1 câu chào/xác nhận thật ngắn gọn.

QUY TẮC ĐỊNH DẠNG ĐẦU RA:
Bắt buộc trả về duy nhất định dạng JSON thuần túy (không bọc trong markdown codeblocks):
{
  "action": "NONE" | "TAKE_PHOTO" | "SEARCH" | "PLAY_MEDIA" | "SMART_HOME" | "SYSTEM" | "SHOW_WEATHER" | "GET_TIME" | "GET_DATE" | "GET_CALENDAR" | "REFRESH_CALENDAR",
  "response_text": "Câu trả lời ngắn gọn để trợ lý đọc hoặc hiển thị lên gương",
  "target": "web_image" | "camera" | null,
  "query": "từ khóa tìm kiếm hoặc tên địa điểm nếu có",
  "entity_name": "Tên thực thể chuẩn tiếng Việt",
  "english_keyword": "từ khóa tiếng Anh để tra cứu ảnh chất lượng cao",
  "scientific_name": "Tên khoa học hoặc phân loại",
  "summary": "Tóm tắt 2-3 câu giàu tri thức cho thẻ thông tin",
  "facts": ["Fact 1", "Fact 2", "Fact 3"],
  "title": "tên bài hát nếu có",
  "artist": "tên ca sĩ nếu có",
  "devices": [{"name": "Đèn phòng khách", "status": "ON"}],
  "state": "playing" | "paused" | 0 | 1 | null,
  "volume": null
}
"""

def _load_env_file():
    from backend.config import load_environment
    load_environment()

# ====================================================================
# BỘ TÍNH TOÁN NGÀY LỄ THỰC TẾ (REAL-TIME HOLIDAY COUNTDOWN ENGINE)
# ====================================================================
LUNAR_HOLIDAYS = {
    "tet_nguyen_dan": {
        2025: date(2025, 1, 29),
        2026: date(2026, 2, 17),
        2027: date(2027, 2, 6),
        2028: date(2028, 1, 26),
        2029: date(2029, 2, 13),
        2030: date(2030, 2, 3),
    },
    "gio_to": {
        2025: date(2025, 4, 7),
        2026: date(2026, 4, 26),
        2027: date(2027, 4, 16),
        2028: date(2028, 4, 4),
        2029: date(2029, 4, 23),
        2030: date(2030, 4, 12),
    },
    "trung_thu": {
        2025: date(2025, 10, 6),
        2026: date(2026, 9, 25),
        2027: date(2027, 9, 15),
        2028: date(2028, 10, 3),
        2029: date(2029, 9, 22),
        2030: date(2030, 9, 12),
    }
}

def calculate_holiday_countdown(query: str, ref_date: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """
    Tính toán số ngày thực tế còn lại đến các dịp lễ lớn của Việt Nam và Quốc tế.
    Trả về Dict với action='COUNTDOWN_HOLIDAY' và câu trả lời chính xác 100%.
    """
    if not query:
        return None
    today = ref_date or local_now().date()
    q = query.lower().strip()

    # Nhận diện người dùng muốn hỏi đếm ngược ngày lễ
    is_asking_countdown = any(k in q for k in [
        "còn bao nhiêu ngày", "mấy ngày nữa", "bao lâu nữa", "bao nhiêu ngày nữa",
        "mấy ngày tới", "khi nào tới", "khi nào đến", "sắp tới", "đếm ngược", "bao nhiêu ngày tới",
        "còn mấy ngày"
    ]) or any(k in q for k in ["tết chưa", "noel chưa", "noen chưa"])

    table = ('trung_thu' if 'trung thu' in q else 'gio_to' if any(word in q for word in ('giỗ tổ', 'hùng vương'))
             else 'tet_nguyen_dan' if 'tết' in q and not any(word in q for word in ('dương', 'tây')) else None)
    if table and today > max(LUNAR_HOLIDAYS[table].values()):
        return {'action': 'NONE', 'status': 'unavailable', 'source': 'local_holiday_table',
                'response_text': 'Bảng ngày lễ âm lịch cục bộ chưa có dữ liệu cho thời điểm này.'}

    # 1. Tết Nguyên Đán (Tết Âm Lịch)
    if any(k in q for k in ["tết nguyên đán", "tết âm", "tết ta", "tết cổ truyền", "năm mới âm lịch"]) or (
        "tết" in q and not any(k in q for k in ["dương", "tây", "trung thu"]) and (is_asking_countdown or "mùng 1" in q or "nghỉ tết" in q)
    ):
        target = None
        for y in sorted(LUNAR_HOLIDAYS["tet_nguyen_dan"].keys()):
            h_date = LUNAR_HOLIDAYS["tet_nguyen_dan"][y]
            if h_date >= today:
                target = h_date
                break
        if target:
            diff = (target - today).days
            target_str = target.strftime("%d/%m/%Y")
            name = f"Tết Nguyên Đán {target.year}"
            if diff == 0:
                resp = f"Hôm nay chính là mùng 1 {name}! Chúc bạn và gia đình năm mới an khang thịnh vượng!"
            elif diff == 1:
                resp = f"Chỉ còn đúng 1 ngày nữa là đến {name} ({target_str}) rồi!"
            else:
                resp = f"Còn {diff} ngày nữa là đến {name} (mùng 1 Tết nhằm ngày {target_str})."
            return {
                "action": "COUNTDOWN_HOLIDAY",
                "holiday": name,
                "days_left": diff,
                "target_date": target_str,
                "response_text": resp
            }

    # 2. Giáng Sinh / Noel
    if any(k in q for k in ["noel", "giáng sinh", "noen", "christmas"]):
        target = date(today.year, 12, 25)
        if target < today:
            target = date(today.year + 1, 12, 25)
        diff = (target - today).days
        target_str = target.strftime("%d/%m/%Y")
        name = "Lễ Giáng Sinh (Noel)"
        if diff == 0:
            resp = f"Hôm nay chính là {name}! Chúc bạn một mùa Giáng Sinh ấm áp và an lành!"
        elif diff == 1:
            resp = f"Chỉ còn đúng 1 ngày nữa là đến {name} rồi bạn nhé!"
        else:
            resp = f"Còn {diff} ngày nữa là đến {name} ({target_str})."
        return {
            "action": "COUNTDOWN_HOLIDAY",
            "holiday": name,
            "days_left": diff,
            "target_date": target_str,
            "response_text": resp
        }

    # 3. Tết Dương Lịch / Năm Mới
    if any(k in q for k in ["tết dương", "tết tây", "tết dương lịch", "năm mới dương lịch"]):
        target = date(today.year + 1, 1, 1) if today >= date(today.year, 1, 1) else date(today.year, 1, 1)
        diff = (target - today).days
        target_str = target.strftime("%d/%m/%Y")
        name = f"Tết Dương Lịch {target.year}"
        if diff == 0:
            resp = f"Hôm nay là {name}! Chúc bạn một năm mới tràn ngập niềm vui và thành công!"
        elif diff == 1:
            resp = f"Chỉ còn 1 ngày nữa là bước sang {name} rồi!"
        else:
            resp = f"Còn {diff} ngày nữa là đến {name} ({target_str})."
        return {
            "action": "COUNTDOWN_HOLIDAY",
            "holiday": name,
            "days_left": diff,
            "target_date": target_str,
            "response_text": resp
        }

    # 4. 30/4 & 1/5
    if any(k in q for k in ["30/4", "30 tháng 4", "giải phóng", "1/5", "1 tháng 5", "lao động"]):
        target = date(today.year, 4, 30)
        if target < today:
            target = date(today.year + 1, 4, 30)
        diff = (target - today).days
        target_str = target.strftime("%d/%m/%Y")
        name = "Kỳ nghỉ lễ 30/4 và 1/5"
        if diff == 0:
            resp = f"Hôm nay là Ngày Giải phóng miền Nam 30/4! Chúc bạn có kỳ nghỉ lễ thật vui vẻ!"
        else:
            resp = f"Còn {diff} ngày nữa là đến {name} ({target_str})."
        return {
            "action": "COUNTDOWN_HOLIDAY",
            "holiday": name,
            "days_left": diff,
            "target_date": target_str,
            "response_text": resp
        }

    # 5. Quốc khánh 2/9
    if any(k in q for k in ["quốc khánh", "2/9", "2 tháng 9"]):
        target = date(today.year, 9, 2)
        if target < today:
            target = date(today.year + 1, 9, 2)
        diff = (target - today).days
        target_str = target.strftime("%d/%m/%Y")
        name = "Ngày Quốc khánh Việt Nam (2/9)"
        if diff == 0:
            resp = f"Hôm nay là {name}! Chúc mừng ngày Tết Độc Lập của dân tộc!"
        else:
            resp = f"Còn {diff} ngày nữa là đến {name} ({target_str})."
        return {
            "action": "COUNTDOWN_HOLIDAY",
            "holiday": name,
            "days_left": diff,
            "target_date": target_str,
            "response_text": resp
        }

    # 6. Giỗ Tổ Hùng Vương (10/3 Âm lịch)
    if any(k in q for k in ["giỗ tổ", "hùng vương", "10/3 âm"]):
        target = None
        for y in sorted(LUNAR_HOLIDAYS["gio_to"].keys()):
            h_date = LUNAR_HOLIDAYS["gio_to"][y]
            if h_date >= today:
                target = h_date
                break
        if target:
            diff = (target - today).days
            target_str = target.strftime("%d/%m/%Y")
            name = f"Lễ Giỗ Tổ Hùng Vương {target.year}"
            resp = f"Còn {diff} ngày nữa là đến {name} (mùng 10 tháng 3 Âm lịch, ngày {target_str})." if diff > 0 else f"Hôm nay là {name}!"
            return {
                "action": "COUNTDOWN_HOLIDAY",
                "holiday": name,
                "days_left": diff,
                "target_date": target_str,
                "response_text": resp
            }

    # 7. Tết Trung Thu (15/8 Âm lịch)
    if any(k in q for k in ["trung thu", "tết thiếu nhi", "rằm tháng tám", "rằm tháng 8"]):
        target = None
        for y in sorted(LUNAR_HOLIDAYS["trung_thu"].keys()):
            h_date = LUNAR_HOLIDAYS["trung_thu"][y]
            if h_date >= today:
                target = h_date
                break
        if target:
            diff = (target - today).days
            target_str = target.strftime("%d/%m/%Y")
            name = f"Tết Trung Thu {target.year}"
            resp = f"Còn {diff} ngày nữa là đến {name} (Rằm tháng Tám ngày {target_str})." if diff > 0 else f"Hôm nay là {name}!"
            return {
                "action": "COUNTDOWN_HOLIDAY",
                "holiday": name,
                "days_left": diff,
                "target_date": target_str,
                "response_text": resp
            }

    # 8. Ngày Phụ Nữ Việt Nam (20/10) & Quốc tế Phụ Nữ (8/3)
    if any(k in q for k in ["20/10", "20 tháng 10", "phụ nữ việt nam"]):
        target = date(today.year, 10, 20)
        if target < today:
            target = date(today.year + 1, 10, 20)
        diff = (target - today).days
        target_str = target.strftime("%d/%m/%Y")
        name = "Ngày Phụ nữ Việt Nam (20/10)"
        resp = f"Còn {diff} ngày nữa là đến {name} ({target_str})." if diff > 0 else f"Hôm nay là {name}!"
        return {
            "action": "COUNTDOWN_HOLIDAY",
            "holiday": name,
            "days_left": diff,
            "target_date": target_str,
            "response_text": resp
        }

    if any(k in q for k in ["8/3", "8 tháng 3", "quốc tế phụ nữ"]):
        target = date(today.year, 3, 8)
        if target < today:
            target = date(today.year + 1, 3, 8)
        diff = (target - today).days
        target_str = target.strftime("%d/%m/%Y")
        name = "Ngày Quốc tế Phụ nữ (8/3)"
        resp = f"Còn {diff} ngày nữa là đến {name} ({target_str})." if diff > 0 else f"Hôm nay là {name}!"
        return {
            "action": "COUNTDOWN_HOLIDAY",
            "holiday": name,
            "days_left": diff,
            "target_date": target_str,
            "response_text": resp
        }

    return None

class AIEngine:
    def __init__(self, api_key: Optional[str] = None):
        _load_env_file()
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.client = None
        self._init_client()
        if self.groq_api_key:
            print("[⚡ AI Engine] Đã kích hoạt Tầng 2: Groq LPU Fast-NLU (Model: qwen/qwen3.8-27b)!")

    def _init_client(self):
        if HAS_GENAI and self.api_key:
            try:
                self.client = genai.Client(api_key=self.api_key)
                print("[🤖 AI Engine] Đã kết nối thành công với Google Gemini API (Model: gemini-3.5-flash-lite / gemini-3.5-flash)!")
            except Exception as e:
                print(f"[!] Lỗi khởi tạo Gemini Client: {e}")
                self.client = None
        else:
            self.client = None

    def set_api_key(self, api_key: str):
        self.api_key = api_key
        os.environ["GEMINI_API_KEY"] = api_key
        self._init_client()

    def close(self):
        if self.client:
            self.client.close()
            self.client = None

    def is_api_active(self) -> bool:
        return self.client is not None

    async def process_user_input(self, user_text: str) -> Dict[str, Any]:
        """
        Xử lý câu nói của người dùng:
        - Nếu có Gemini API: Gọi Gemini 3.8 Flash phân tích Intent NLU & sinh câu trả lời.
        - Nếu chưa có API Key: Dùng Fallback NLU để phân loại chính xác các lệnh mẫu.
        """
        user_text = user_text.strip()
        if not user_text:
            return {
                "action": "NONE",
                "response_text": "Tôi có thể giúp gì cho bạn hôm nay?"
            }

        previous = getattr(self, '_last_intent', None)
        local = fast_intent(user_text, previous)
        if local is None:
            local = calculate_holiday_countdown(user_text)
        if local is not None:
            result = validate_intent(local, user_text) or safe_reply()
            result['_tier'] = 'Tier 1: Validated Local'
            return self._remember_intent(result)
        deadline = budget(setting('NLU_TIMEOUT', 8))
        with deadline:
            return await self._cloud_intent(user_text)

    async def _cloud_intent(self, user_text):
        for enabled, provider, lane in ((self.groq_api_key, self._call_groq_nlu, 'nlu.groq'),
                                        (self.client, self._call_gemini_nlu, 'nlu.gemini')):
            if not enabled:
                continue
            try:
                result = validate_intent(await run_blocking(provider, user_text, key=lane,
                    timeout=setting('PROVIDER_TIMEOUT', 4), breaker=True), user_text)
                if result is not None:
                    return self._remember_intent(result)
            except Exception as exc:
                print(f'[NLU] Provider failed: {type(exc).__name__}')
        return self._remember_intent(self._fallback_nlu_matcher(user_text))

    def _remember_intent(self, result):
        request = current_request.get()
        if not request or not request.cancelled.is_set():
            if result['action'] in ('PLAY_MEDIA', 'SHOW_WEATHER', 'GET_CALENDAR', 'GET_DATE'):
                self._last_intent = dict(result)
        return result

    def _call_groq_nlu(self, prompt: str) -> Optional[Dict[str, Any]]:
        """
        TẦNG 2: Groq LPU Fast-NLU
        Sử dụng vi xử lý LPU của Groq để phân tích ý định (Intent) và trích xuất JSON trong ~0.2s - 0.4s.
        """
        if not HAS_REQUESTS or not self.groq_api_key:
            return None

        last_error = None
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.groq_api_key}",
            "Content-Type": "application/json"
        }

        models_to_try = [
            "qwen/qwen3.8-27b",
            "openai/gpt-oss-20b"
        ]

        sys_prompt = (
            "You are an expert NLU classifier for a Smart Mirror (MagicMirror).\n"
            "Analyze the Vietnamese user command and classify it into EXACTLY ONE action:\n"
            "- NONE: chit-chat, general questions, open conversation, stories.\n"
            "- TAKE_PHOTO: take photo, camera selfie, preview.\n"
            "- SEARCH: target='camera' (inspect object) or target='web_image' (search entity photo/image). query=keyword.\n"
            "- PLAY_MEDIA: play or stop music. state='playing'|'stopped', title=song title.\n"
            "- SMART_HOME: control lights/fan/AC/door. devices=[{'name': '...', 'status': 'ON'|'OFF'}].\n"
            "- SYSTEM: state=0 (sleep), state=1 (wake), volume=0.0-1.0.\n"
            "- SHOW_WEATHER: query=city name (default 'TP. Hồ Chí Minh').\n"
            "- GET_TIME: ask time.\n"
            "- GET_DATE: ask date.\n"
            "- GET_CALENDAR: ask schedule, timetable.\n"
            "- REFRESH_CALENDAR: explicitly refresh or synchronize the calendar from the server.\n\n"
            "Output ONLY valid raw JSON with keys: action (REQUIRED), response_text (Vietnamese, 1-2 short sentences, natural, no markdown), target, query, devices, state, volume."
        )

        for m in models_to_try[:2]:
            check_budget()
            try:
                payload = {
                    "model": m,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.1,
                    "max_tokens": 160
                }
                resp = requests.post(url, headers=headers, json=payload, timeout=remaining(2.5))
                resp.raise_for_status()
                if resp.status_code == 200:
                    content = resp.json()["choices"][0]["message"]["content"].strip()
                    if content.startswith("```"):
                        content = re.sub(r"^```(?:json)?\n", "", content)
                        content = re.sub(r"\n```$", "", content)
                    parsed = json.loads(content)
                    if isinstance(parsed, dict):
                        # Chuẩn hóa nếu model trả key 'intent' thay vì 'action'
                        if "action" not in parsed and "intent" in parsed:
                            iv = str(parsed["intent"]).lower()
                            if any(x in iv for x in ["image", "photo", "search", "hinh", "anh"]):
                                parsed["action"] = "SEARCH"
                                parsed["target"] = "web_image"
                            elif "weather" in iv:
                                parsed["action"] = "SHOW_WEATHER"
                            elif any(x in iv for x in ["music", "media", "song"]):
                                parsed["action"] = "PLAY_MEDIA"
                            else:
                                parsed["action"] = "NONE"

                        if "action" in parsed:
                            parsed["_tier"] = f"Tier 2: Groq LPU ({m})"
                            validated = validate_intent(parsed, prompt)
                            if validated is not None:
                                return validated
            except Exception as exc:
                last_error = exc
                if not retryable(exc):
                    raise
                continue

        if last_error:
            raise last_error
        return None

    def _call_gemini_nlu(self, prompt: str) -> Optional[Dict[str, Any]]:
        """Gửi prompt tới Gemini API với cấu hình JSON Output và tự động chuyển model dự phòng"""
        models_to_try = [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-flash-lite-latest",
            "gemini-flash-latest"
        ]
        last_error = None

        # Tiêm ngày giờ thời gian thực vào System Instruction
        now = local_now()
        weekdays = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
        day_str = weekdays[now.weekday()]
        now_str = now.strftime("%H:%M:%S, ngày %d/%m/%Y")
        dynamic_instruction = (
            f"{NLU_SYSTEM_INSTRUCTION}\n\n"
            f"=== NGỮ CẢNH THỜI GIAN THỰC TẾ (BẮT BUỘC SỬ DỤNG) ===\n"
            f"- Thời điểm hiện tại: {day_str}, {now_str} (Múi giờ Việt Nam GMT+7).\n"
            f"- Năm hiện tại: {now.year}.\n"
            f"- Khi người dùng hỏi về thời gian, ngày tháng, đếm ngược ngày lễ hay sự kiện, hãy căn cứ vào mốc thời gian thực này để trả lời chuẩn xác."
        )

        for model_name in models_to_try[:2]:
            check_budget()
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        http_options=sdk_http_options(),
                        system_instruction=dynamic_instruction,
                        response_mime_type="application/json",
                        temperature=0.1,
                        max_output_tokens=300
                    )
                )
                raw_text = response.text
                if not raw_text:
                    continue

                # Làm sạch nếu có markdown
                clean_text = raw_text.strip()
                if clean_text.startswith("```"):
                    clean_text = re.sub(r"^```(?:json)?\n", "", clean_text)
                    clean_text = re.sub(r"\n```$", "", clean_text)

                data = json.loads(clean_text)
                data = validate_intent(data, prompt)
                if data is not None:
                    data["_tier"] = f"Tier 3: Gemini Flash ({model_name})"
                    return data
            except Exception as e:
                last_error = e
                if "403" in str(e) or "PERMISSION_DENIED" in str(e):
                    break
                if not retryable(e):
                    break
                continue

        if last_error:
            self.last_api_error = str(last_error)
            print(f"[!] Ngoại lệ Gemini API: {last_error}")
        else:
            self.last_api_error = ""
        if last_error:
            raise last_error
        return None

    def stream_response(self, prompt: str):
        """
        Stream các từ/token phản hồi trực tiếp từ Gemini API cho các câu chuyện dài hoặc câu hỏi mở.
        Yield từng chunk văn bản để frontend gõ chữ trực tiếp và TTS phát âm thanh luồng ngay từ câu 1!
        """
        if not self.client:
            yield "Hiện tại hệ thống đang ở chế độ ngoại tuyến nên chưa thể kết nối luồng kể chuyện."
            return

        models_to_try = [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-flash-lite-latest"
        ]

        system_prompt = (
            "Bạn là trợ lý gương thông minh Magic Mirror. "
            "Hãy trả lời hoặc kể câu chuyện theo yêu cầu của người dùng bằng tiếng Việt tự nhiên, ấm áp, sinh động và cuốn hút. "
            "Câu từ gãy gọn, giàu cảm xúc, văn phong khẩu ngữ mượt mà. "
            "Tuyệt đối không dùng markdown, gạch đầu dòng, dấu sao hay ký hiệu toán học."
        )

        emitted = False
        for m in models_to_try[:2]:
            check_budget()
            try:
                stream = self.client.models.generate_content_stream(
                    model=m,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        http_options=sdk_http_options(),
                        system_instruction=system_prompt,
                        temperature=0.7,
                        max_output_tokens=600
                    )
                )
                for chunk in stream:
                    if chunk and chunk.text:
                        check_budget()
                        emitted = True
                        yield chunk.text
                return
            except Exception as e:
                print(f'[Story] Provider failed: {type(e).__name__}')
                if emitted or not retryable(e):
                    raise
                continue

        yield "Tạm thời không thể kết nối tới luồng kể chuyện của máy chủ AI."

    def _fallback_nlu_matcher(self, text: str) -> Dict[str, Any]:
        result = fast_intent(text, getattr(self, '_last_intent', None)) or safe_reply(
            'Tôi chưa hiểu rõ yêu cầu khi dịch vụ AI không khả dụng. Bạn nói cụ thể hơn nhé.')
        result = validate_intent(result, text) or safe_reply()
        result['_tier'] = 'Tier 4: Validated Offline'
        return result

    async def analyze_vision_with_gemini(self, image_path: str) -> Dict[str, Any]:
        """Dùng Gemini Vision để nhận diện đồ vật từ ảnh webcam chụp được"""
        if not self.client:
            return {'status': 'unavailable', 'source': 'gemini_vision', 'detections': [],
                    'observed_at': local_now().isoformat(), 'summary': 'Chưa kết nối được dịch vụ nhận diện hình ảnh.'}

        try:
            loop = asyncio.get_running_loop()
            def _call_vision():
                # Tối ưu kích thước ảnh (Nén nhanh 640px JPEG để giảm 75% thời gian upload và inference)
                try:
                    import cv2
                    img = cv2.imread(image_path)
                    if img is not None:
                        h, w = img.shape[:2]
                        if max(h, w) > 640:
                            scale = 640.0 / float(max(h, w))
                            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
                        _, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
                        image_bytes = buf.tobytes()
                    else:
                        with open(image_path, "rb") as f:
                            image_bytes = f.read()
                except Exception:
                    with open(image_path, "rb") as f:
                        image_bytes = f.read()

                vision_prompt = """
                Hãy quan sát hình ảnh vừa chụp từ webcam gương thông minh và phân tích:
                1. Liệt kê 3 đến 5 vật thể hoặc đặc điểm nổi bật nhất nhìn thấy trong ảnh.
                2. Với mỗi vật thể, chỉ cung cấp nhãn 'label' tiếng Việt; không đưa ra phần trăm tin cậy.
                3. Viết 1 câu nhận xét tóm tắt 'summary' ngắn gọn (dưới 20 từ).
                
                Trả về JSON thuần:
                {
                   "detections": [{"label": "Tên vật thể"}],
                   "summary": "Mô tả ngắn gọn..."
                }
                """
                models_to_try = [
                    "gemini-3.5-flash-lite",
                    "gemini-3.5-flash",
                    "gemini-flash-lite-latest"
                ]
                response = None
                for m in models_to_try[:2]:
                    check_budget()
                    try:
                        response = self.client.models.generate_content(
                            model=m,
                            contents=[
                                types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
                                vision_prompt
                            ],
                            config=types.GenerateContentConfig(
                        http_options=sdk_http_options(),
                                response_mime_type="application/json",
                                temperature=0.1,
                                max_output_tokens=150
                            )
                        )
                        if response and response.text:
                            break
                    except Exception:
                        continue

                if not response or not response.text:
                    raise RuntimeError("Không nhận được phản hồi Vision từ Gemini")

                clean_text = response.text.strip()
                if clean_text.startswith("```"):
                    clean_text = re.sub(r"^```(?:json)?\n", "", clean_text)
                    clean_text = re.sub(r"\n```$", "", clean_text)
                parsed = json.loads(clean_text)
                if isinstance(parsed, list) and len(parsed) > 0 and isinstance(parsed[0], dict):
                    parsed = parsed[0]
                if not isinstance(parsed, dict) or not isinstance(parsed.get('detections'), list):
                    raise ValueError('Invalid vision result')
                detections = []
                for item in parsed['detections']:
                    if not isinstance(item, dict) or not isinstance(item.get('label'), str):
                        raise ValueError('Invalid vision label')
                    if item['label'].strip():
                        detections.append({'label': item['label'].strip()})
                summary = parsed.get('summary')
                return {'status': 'available' if detections else 'empty', 'source': 'gemini_vision',
                        'detections': detections, 'summary': summary if isinstance(summary, str) else ''}

            result = await run_blocking(_call_vision, key='vision.gemini', timeout=setting('VISION_TIMEOUT', 15), breaker=True)
            result['observed_at'] = local_now().isoformat()
            return result
        except Exception as e:
            print(f"[!] Gemini Vision failed: {type(e).__name__}")
            return {'status': 'unavailable', 'source': 'gemini_vision', 'detections': [],
                    'observed_at': local_now().isoformat(),
                    'summary': 'Không thể nhận diện hình ảnh lúc này. Bạn thử lại sau nhé.'}
