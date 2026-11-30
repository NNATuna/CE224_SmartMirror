"""Local and cloud intent routing, Gemini story streaming and image analysis."""

from backend.ai.intent_policy import ACTIONS, INTENT_TEXT_FIELDS, fast_intent, offline_concept_reply, validate_intent, safe_reply
from backend.controllers.request_session import current_request
from backend.services.holiday_service import HOLIDAY_NAMES, calculate_holiday_countdown as calculate_holiday_countdown
from backend.utils.dates import local_now
from backend.utils.execution import budget, remaining, check_budget, run_blocking, setting, sdk_http_options, retryable
import json
import os
import re
import sys
from typing import Dict, Any, Optional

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

_CLOUD_INTENT_RULES = f"""
Chọn tác vụ theo thông tin người dùng muốn biết. Câu hỏi định nghĩa, ý nghĩa, nguồn gốc, so sánh
hoặc chỉ nêu tên ngày lễ trả action NONE và giải thích bằng tiếng Việt.
Ví dụ "Ngày Phụ nữ Việt Nam là gì?" trả NONE.
Với câu hỏi "vì sao" hoặc "như thế nào" về một chủ đề, trả lời trực tiếp nguyên nhân hoặc quá trình được hỏi.
Hỏi ngày một dịp lễ diễn ra trả GET_DATE kèm holiday_id.
Hỏi còn bao lâu hoặc bao nhiêu ngày đến dịp lễ trả COUNTDOWN_HOLIDAY kèm holiday_id.
Hỏi cả ngày diễn ra và số ngày còn lại cũng dùng COUNTDOWN_HOLIDAY.
Backend tính ngày và số ngày từ lịch cục bộ. Với hai tác vụ ngày lễ, dùng holiday_year là năm
dương lịch nếu người dùng chỉ định một năm hoặc nói "năm nay", "năm sau". Khi người dùng không
chỉ định năm, bỏ qua trường holiday_year. Dùng một trong các mã ngày lễ sau:
{', '.join(f'{key} = {name}' for key, name in HOLIDAY_NAMES.items())}.
"""
_NLU_RESPONSE_SCHEMA = {
    'type': 'object',
    'required': ['action'],
    'properties': {
        'action': {'type': 'string', 'enum': sorted(ACTIONS)},
        **{field: {'type': 'string'} for field in INTENT_TEXT_FIELDS},
        'holiday_id': {'type': 'string', 'enum': sorted(HOLIDAY_NAMES)},
        'holiday_year': {'type': 'integer'},
        'countdown': {'type': 'integer'},
        'state': {'anyOf': [{'type': 'integer'}, {'type': 'string'}]},
        'volume': {'type': 'number'},
        'volume_delta': {'type': 'number'},
        'facts': {'type': 'array', 'items': {'type': 'string'}},
        'devices': {
            'type': 'array',
            'items': {'type': 'object', 'required': ['name', 'status'],
                      'properties': {'name': {'type': 'string'}, 'status': {'type': 'string'}}},
        },
    },
}

NLU_SYSTEM_INSTRUCTION = """
Bạn là hệ thống trí tuệ nhân tạo NLU Router điều khiển Gương thông minh MagicMirror (Smart Mirror).
Người dùng sẽ nói hoặc gửi câu lệnh bằng tiếng Việt. Nhiệm vụ của bạn là:
1. Chọn đúng một action theo yêu cầu của người dùng:
   - NONE: Hội thoại và hỏi đáp kiến thức chung. Hãy giải thích trực tiếp các câu hỏi về khái niệm như "thời tiết là gì?", "thời tiết khác khí hậu như thế nào?" hoặc "lịch trình là gì?".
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
       * Khi tạm dừng: state = "paused". Khi tắt/dừng: state = "stopped". Khi phát tiếp bài hiện tại: state = "resume".
   - SMART_HOME: Bật/tắt đèn, máy lạnh, khóa cửa phòng (ví dụ: "Bật đèn phòng khách", "tắt điều hòa", "khóa cửa").
   - SYSTEM:
       * Đi ngủ, tắt màn hình, tắt gương -> state = 0
       * Thức dậy, bật màn hình, mở gương -> state = 1
       * Tăng/giảm âm lượng -> volume = 0.0 đến 1.0
   - SHOW_WEATHER: Hỏi số liệu thời tiết hiện tại hoặc dự báo. 'query' chỉ chứa tên địa điểm, giữ dấu tiếng Việt và bỏ cụm chỉ ngày. Để trống nếu người dùng không nói địa điểm.
   - GET_TIME: Hỏi bây giờ là mấy giờ.
   - GET_DATE: Hỏi thứ hoặc ngày. Với ngày thông thường, trích cụm ngày/thứ tiếng Việt vào 'query' nếu câu hỏi chỉ định.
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

Trả JSON theo schema, chỉ gồm action và các trường có giá trị cho yêu cầu.
Với action NONE, điền câu trả lời trong response_text.
""" + _CLOUD_INTENT_RULES

def _load_env_file():
    from backend.config import load_environment
    load_environment()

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
                print("[🤖 AI Engine] Đã khởi tạo Gemini Client (gemini-3.5-flash-lite / gemini-3.5-flash).")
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
        """Use local rules for clear requests and cloud NLU for open questions."""
        user_text = user_text.strip()
        if not user_text:
            return {
                "action": "NONE",
                "response_text": "Tôi có thể giúp gì cho bạn hôm nay?"
            }

        previous = getattr(self, '_last_intent', None)
        result = validate_intent(fast_intent(user_text, previous), user_text)
        if result is not None:
            result['_tier'] = 'Tier 1: Validated Local'
            return self._remember_intent(result)
        deadline = budget(setting('NLU_TIMEOUT', 8))
        with deadline:
            return await self._cloud_intent(user_text)

    async def _cloud_intent(self, user_text):
        providers = (
            (self.groq_api_key, self._call_groq_nlu, 'nlu.groq', setting('PROVIDER_TIMEOUT', 4)),
            (self.client, self._call_gemini_nlu, 'nlu.gemini', setting('NLU_TIMEOUT', 8)),
        )
        for enabled, provider, lane, timeout in providers:
            if not enabled:
                continue
            try:
                result = validate_intent(await run_blocking(provider, user_text, key=lane,
                    timeout=timeout, breaker=True), user_text)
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
            "- NONE: chit-chat and knowledge questions. Explain definitions directly, e.g. 'thời tiết là gì?', 'thời tiết khác khí hậu như thế nào?', or 'lịch trình là gì?'.\n"
            "- TAKE_PHOTO: take photo, camera selfie, preview.\n"
            "- SEARCH: target='camera' (inspect object) or target='web_image' (search entity photo/image). query=keyword.\n"
            "- PLAY_MEDIA: play, pause, resume or stop music. state='playing'|'paused'|'resume'|'stopped', title=song title.\n"
            "- SMART_HOME: control lights/fan/AC/door. devices=[{'name': '...', 'status': 'ON'|'OFF'}].\n"
            "- SYSTEM: state=0 (sleep), state=1 (wake), volume=0.0-1.0.\n"
            "- SHOW_WEATHER: actual conditions or forecast. Put only the place name in query, keeping accents. Leave query empty when no place is requested.\n"
            "- GET_TIME: ask time.\n"
            "- GET_DATE: ask for the weekday or date. For ordinary dates, put the Vietnamese date or weekday expression in query if specified.\n"
            "- GET_CALENDAR: ask schedule, timetable.\n"
            "- REFRESH_CALENDAR: explicitly refresh or synchronize the calendar from the server.\n\n"
            f"Today on the mirror is {local_now():%d/%m/%Y}.\n"
            f"{_CLOUD_INTENT_RULES}\n"
            "Output ONLY valid raw JSON with keys: action (REQUIRED), response_text (Vietnamese, natural, no markdown), "
            "target, query, devices, state, volume, holiday_id, holiday_year."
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
        models_to_try = (
            ("gemini-3.5-flash-lite", types.ThinkingLevel.MINIMAL),
            ("gemini-3.5-flash", types.ThinkingLevel.LOW),
        )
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

        for model_name, thinking_level in models_to_try:
            check_budget()
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        http_options=sdk_http_options(setting('NLU_TIMEOUT', 8)),
                        system_instruction=dynamic_instruction,
                        response_mime_type="application/json",
                        response_json_schema=_NLU_RESPONSE_SCHEMA,
                        thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
                        temperature=0.1,
                        max_output_tokens=1024,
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

        models_to_try = (
            ("gemini-3.5-flash", types.ThinkingLevel.LOW),
            ("gemini-3.5-flash-lite", types.ThinkingLevel.MINIMAL),
        )

        system_prompt = (
            "Bạn là trợ lý gương thông minh Magic Mirror. "
            "Hãy trả lời hoặc kể câu chuyện theo yêu cầu của người dùng bằng tiếng Việt tự nhiên, ấm áp, sinh động và cuốn hút. "
            "Câu từ gãy gọn, giàu cảm xúc, văn phong khẩu ngữ mượt mà. "
            "Nếu người dùng không yêu cầu độ dài, hãy kể một câu chuyện trọn vẹn trong khoảng 6 đến 10 câu. "
            "Tuyệt đối không dùng markdown, gạch đầu dòng, dấu sao hay ký hiệu toán học."
        )

        emitted = False
        for model, thinking_level in models_to_try:
            check_budget()
            try:
                finish_reason = None
                stream = self.client.models.generate_content_stream(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        http_options=sdk_http_options(20, server_timeout=remaining(60)),
                        system_instruction=system_prompt,
                        thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
                        temperature=0.7,
                        max_output_tokens=3072,
                    )
                )
                for chunk in stream:
                    if chunk and chunk.text:
                        check_budget()
                        emitted = True
                        yield chunk.text
                    if chunk and chunk.candidates:
                        finish_reason = chunk.candidates[0].finish_reason or finish_reason
                if finish_reason == types.FinishReason.MAX_TOKENS:
                    raise ValueError('Story reached the output token limit')
                if not emitted:
                    raise ValueError('Empty story stream')
                return
            except Exception as e:
                print(f"[Story] {model} failed: {getattr(e, 'code', None) or type(e).__name__}")
                if emitted or not retryable(e):
                    raise
                continue

        yield "Tạm thời không thể kết nối tới luồng kể chuyện của máy chủ AI."

    def _fallback_nlu_matcher(self, text: str) -> Dict[str, Any]:
        result = (fast_intent(text, getattr(self, '_last_intent', None))
                  or offline_concept_reply(text)
                  or safe_reply('Tôi chưa hiểu rõ yêu cầu khi dịch vụ AI không khả dụng. Bạn nói cụ thể hơn nhé.'))
        result = validate_intent(result, text) or safe_reply()
        result['_tier'] = 'Tier 4: Validated Offline'
        return result

    async def analyze_vision_with_gemini(self, image_path: str) -> Dict[str, Any]:
        """Dùng Gemini Vision để nhận diện đồ vật từ ảnh webcam chụp được"""
        if not self.client:
            return {'status': 'unavailable', 'source': 'gemini_vision', 'detections': [],
                    'observed_at': local_now().isoformat(), 'summary': 'Chưa kết nối được dịch vụ nhận diện hình ảnh.'}

        try:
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
                models_to_try = (
                    ("gemini-3.5-flash-lite", types.ThinkingLevel.MINIMAL),
                    ("gemini-3.5-flash", types.ThinkingLevel.LOW),
                )
                schema = {
                    "type": "object",
                    "properties": {
                        "detections": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {"label": {"type": "string"}},
                                "required": ["label"],
                            },
                        },
                        "summary": {"type": "string"},
                    },
                    "required": ["detections", "summary"],
                }
                last_error = None
                for model, thinking_level in models_to_try:
                    check_budget()
                    try:
                        response = self.client.models.generate_content(
                            model=model,
                            contents=[
                                types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
                                vision_prompt
                            ],
                            config=types.GenerateContentConfig(
                                http_options=sdk_http_options(8),
                                response_mime_type="application/json",
                                response_json_schema=schema,
                                thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
                                temperature=0.1,
                                max_output_tokens=512,
                            )
                        )
                        if not response or not response.text:
                            raise ValueError('Empty vision response')

                        clean_text = response.text.strip()
                        if clean_text.startswith("```"):
                            clean_text = re.sub(r"^```(?:json)?\n", "", clean_text)
                            clean_text = re.sub(r"\n```$", "", clean_text)
                        parsed = json.loads(clean_text)
                        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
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
                    except Exception as exc:
                        last_error = exc
                raise last_error

            result = await run_blocking(_call_vision, key='vision.gemini', timeout=setting('VISION_TIMEOUT', 15), breaker=True)
            result['observed_at'] = local_now().isoformat()
            return result
        except Exception as e:
            print(f"[!] Gemini Vision failed: {getattr(e, 'code', None) or type(e).__name__}")
            return {'status': 'unavailable', 'source': 'gemini_vision', 'detections': [],
                    'observed_at': local_now().isoformat(),
                    'summary': 'Không thể nhận diện hình ảnh lúc này. Bạn thử lại sau nhé.'}
