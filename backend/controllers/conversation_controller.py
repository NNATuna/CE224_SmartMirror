"""User prompt routing and streamed stories.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import re
import threading
import time
from typing import Any, Dict

from backend.services.calendar_service import get_calendar_service
from backend.utils.text import _remove_vietnamese_accents


class ConversationControllerMixin:
    """User prompt routing and streamed stories."""

    async def handle_user_prompt(self, user_text: str, stt_latency: float = 0.0) -> Dict[str, Any]:
        """
        Tiếp nhận câu nói của người dùng, chuyển tới Gemini 3.8 Flash NLU Router
        để phân tích ý định và tự động kích hoạt Action tương ứng trên gương.
        """
        # Hủy timeout lắng nghe ngay khi có câu nói mới
        if self._listen_timeout_task and not self._listen_timeout_task.done():
            self._listen_timeout_task.cancel()
            self._listen_timeout_task = None

        if not self.ai:
            print("[!] AIEngine chưa được khởi tạo.")
            return {}

        print(f"\n[🗣️ Người dùng]: '{user_text}'")

        # -----------------------------------------------------------------
        # TỰ ĐỘNG BÓC TÁCH VÀ XỬ LÝ TỪ KHÓA ĐÁNH THỨC 'HEY MIRROR'
        # -----------------------------------------------------------------
        # Mẫu nhận diện các biến thể phát âm của 'Hey Mirror' từ STT
        wakeword_pattern = r'^(hey|hay|hây|ê|ok|này|hai|he|hê)\s*(mirror|mi\s*rơ|mi\s*rô|mê\s*rơ)?[,\s]*'
        matched_wake = re.match(wakeword_pattern, user_text.strip(), flags=re.I)

        wake_only_phrases = {
            "hey mirror", "hay mirror", "hây mirror", "ê mirror", "ok mirror", "này mirror",
            "hai mi rơ", "he mi rơ", "hê mi rơ", "he mi rô", "hê mi rô", "hai mi rô",
            "mi rơ", "mê rơ", "mi rô", "em đi rồi", "thầy mi rơ", "thay mi ro"
        }
        clean_check = re.sub(r'[.,?!;:\s]', '', user_text.strip().lower())
        is_just_wakeword = any(clean_check == re.sub(r'\s', '', w) for w in wake_only_phrases)

        if matched_wake or is_just_wakeword:
            cleaned_text = re.sub(wakeword_pattern, '', user_text.strip(), flags=re.I).strip()
            print(f"[🔥 Wakeword STT] Nhận diện 'Hey Mirror' qua giọng nói. Lệnh kèm theo: '{cleaned_text}'")
            if self.current_state == 0:
                if self.display:
                    self.display.turn_on()
                await self.set_state(1, text="Gương đã hoạt động", sub_state="idle")

            if not cleaned_text:
                if self.mic:
                    self.mic.flush_speech_buffer(0.65)
                await self.ai_listen("Chào bạn, tôi đang lắng nghe...", timeout_sec=10.0)
                return {"action": "WAKEWORD_LISTEN"}
            user_text = cleaned_text

        # -----------------------------------------------------------------
        # XỬ LÝ NGỮ CẢNH ĐẶC BIỆT: KHI ĐANG TRONG CHẾ ĐỘ CHỜ TẠO DÁNG CHỤP ẢNH
        # (Ưu tiên xử lý trước để lệnh hủy/chụp không bị nuốt bởi barge-in)
        # -----------------------------------------------------------------
        if self.photo_mode_active:
            norm = _remove_vietnamese_accents(user_text.strip().lower())
            clean_norm = re.sub(r'[^\w\s]', ' ', norm)
            clean_norm = re.sub(r'\s+', ' ', clean_norm).strip()

            # 1. Nhóm từ khóa HỦY CHỤP
            cancel_keywords = [
                "huy", "thoi", "khong chup", "khong chup nua", "thoi khong chup",
                "tat camera", "dong camera", "tat di", "dong lai", "dong di",
                "thoat", "thoat camera", "dung lai", "dung chup", "dung", "ngung", "ngung chup", "bo qua",
                "khong can", "quay lai", "ve man hinh chinh", "cancel", "stop", "exit", "close", "thui", "hui",
                "tat may anh", "dong may anh", "huy bo", "khong can nua", "thoi khoi"
            ]
            is_cancel = False
            if "thoi tiet" not in clean_norm:
                for k in cancel_keywords:
                    if k == clean_norm or re.search(r'\b' + re.escape(k) + r'\b', clean_norm):
                        is_cancel = True
                        break

            if is_cancel:
                print(f"[📸 Camera] Nhận lệnh hủy từ giọng nói: '{user_text}'")
                await self.cancel_photo_mode(speak=True)
                return {"action": "CANCEL_PHOTO"}

            # 2. Nhóm từ khóa KÍCH HOẠT CHỤP (bao gồm cả biến thể nghe nhầm 'chộp' từ STT)
            capture_keywords = [
                "chup", "chup anh", "chup hinh", "bat dau", "bat dau chup", "chup di",
                "chup nao", "chup ho", "chup giup", "chup ngay", "chup luon", "bam may",
                "bam chup", "1 2 3", "mot hai ba", "ba hai mot", "3 2 1", "tach",
                "san sang", "xong roi", "ok chup", "chup nhe", "chup cho toi",
                "chup toi", "chup minh", "chup em", "chup buc anh", "chup tam anh",
                "ok", "chup dc", "chup duoc", "chup xong", "chup thu", "chup luon di",
                "start", "capture", "photo", "smile", "cuoi len", "chup luon",
                # Dung sai cho STT nghe nhầm 'chụp' -> 'chộp'
                "chop", "chop anh", "chop hinh", "chop di", "chop nao", "chop ho",
                "chop giup", "chop ngay", "chop luon", "bam chop"
            ]
            is_capture = any(k in clean_norm for k in ["chup", "chop", "capture", "smile", "bam may", "tach"]) or any(
                k == clean_norm or re.search(r'\b' + re.escape(k) + r'\b', clean_norm) for k in capture_keywords
            )

            if is_capture:
                print(f"[📸 Camera] Nhận lệnh kích hoạt chụp từ giọng nói: '{user_text}'")
                if self.tts:
                    self.tts.stop()
                await self.start_photo_countdown(countdown=3)
                return {"action": "START_PHOTO_COUNTDOWN"}

            # 3. Nếu người dùng ra lệnh bất kỳ khác (vd: "mấy giờ rồi", "bật nhạc", "thời tiết"):
            # Tự động hủy camera (không đọc "đã hủy chụp ảnh" để tránh chèn lời) và tiếp tục thực thi lệnh!
            print(f"[📸 Camera] Nhận lệnh mới khi đang mở camera: '{user_text}'. Tự động đóng camera và xử lý lệnh...")
            await self.cancel_photo_mode(speak=False)

        # -----------------------------------------------------------------
        # CẮT LỜI NHANH QUA GIỌNG NÓI (VOICE BARGE-IN FAST-PATH)
        # -----------------------------------------------------------------
        norm_txt = _remove_vietnamese_accents(user_text.strip().lower())
        norm_clean = re.sub(r'[^\w\s]', ' ', norm_txt)
        norm_clean = re.sub(r'\s+', ' ', norm_clean).strip()
        stop_cmds = {
            "dung", "dung lai", "dung noi", "ngung", "ngung noi", "thoi", "thoi duoc roi",
            "thoi di", "im", "im di", "im lang", "tat tieng", "stop", "be quiet", "shut up",
            "huy", "huy chup", "tat camera", "dong camera", "thoat camera"
        }
        if norm_clean in stop_cmds or (self.current_sub_state == "speaking" and any(norm_clean.startswith(sp) for sp in ["dung", "thoi", "im", "stop"])):
            print(f"[⚡ BARGE-IN VOICE] Nhận khẩu lệnh cắt lời: '{user_text}'")
            await self.stop_speaking()
            return {"action": "STOP_SPEAKING", "response_text": "Đã dừng nói."}

        # -----------------------------------------------------------------
        # XỬ LÝ NHANH YÊU CẦU KỂ CHUYỆN (FULL END-TO-END STREAMING)
        # -----------------------------------------------------------------
        norm_t = _remove_vietnamese_accents(user_text.strip().lower())
        is_story_intent = any(k in norm_t for k in [
            "ke chuyen", "ke mot cau chuyen", "ke cho toi", "ke su tich", "ke truyen",
            "ke chuyen co tich", "ke chuyen ngu ngon", "ke chuyen ma", "ke mot chuyen",
            "ke ve", "ke toi nghe", "ke em nghe"
        ]) and not any(k in norm_t for k in ["chuyen cuoi", "chuyen hai", "chuyen vui", "tieu lam"])

        if is_story_intent and self.ai and self.ai.is_api_active():
            print(f"[⚡ Streaming Story Engine] Phát hiện yêu cầu kể chuyện: '{user_text}'. Khởi chạy End-to-End Stream...")
            return await self.stream_ai_story(user_text)

        await self.ai_think(f"Đang xử lý: '{user_text}'")

        print(f"   🧠 [2/2: HYBRID NLU] Đang phân tích ý định (Fast-Path -> Groq LPU -> Gemini)...")
        t0 = time.perf_counter()
        result = await self.ai.process_user_input(user_text)
        llm_latency = time.perf_counter() - t0
        tier_source = result.get("_tier", "Hybrid NLU")

        action = result.get("action", "NONE").upper()
        resp_text = result.get("response_text", "")
        query = result.get("query", "")
        device = result.get("device", "")
        state = result.get("state", "")

        total_time = stt_latency + llm_latency

        print("\n" + "═"*75)
        print("🤖 KẾT QUẢ XỬ LÝ TOÀN DIỆN (STT ➔ NLU ➔ AI RESPONSE)")
        print("═"*75)
        print(f"  • 🗣️ Câu nói của bạn      : \"{user_text}\"")
        print(f"  • 🎯 Phân loại Ý định     : [{action}]")
        print(f"  • ⚡ Nguồn giải mã NLU    : {tier_source}")
        if query:
            print(f"  • 🔍 Truy vấn / Tìm kiếm   : {query}")
        if device:
            print(f"  • 💡 Thiết bị điều khiển  : {device} (Trạng thái: {state})")
        print(f"  • 💬 Phản hồi của Gương   : \"{resp_text}\"")
        print("-" * 75)
        if stt_latency > 0:
            print(f"  ⏱️ Độ trễ STT giải mã      : {stt_latency:.3f}s")
            print(f"  ⏱️ Độ trễ NLU xử lý        : {llm_latency:.3f}s ({tier_source})")
            print(f"  ⚡ TỔNG THỜI GIAN TOÀN TRÌNH: {total_time:.3f}s")
        else:
            print(f"  ⏱️ Độ trễ NLU xử lý        : {llm_latency:.3f}s ({tier_source})")
        print("═"*75 + "\n")

        if action in ["NONE", "COUNTDOWN_HOLIDAY"]:
            await self.ai_speak(resp_text)

        elif action == "TAKE_PHOTO":
            countdown = result.get("countdown", 3)
            await self.take_photo(countdown=countdown)

        elif action == "CANCEL_PHOTO":
            await self.cancel_photo_mode()

        elif action == "SEARCH":
            target = (result.get("target") or "web_image").lower()
            if target == "camera":
                await self.search_camera_vision()
            else:
                raw_q = result.get("query") or user_text
                # Loại bỏ các từ yêu cầu mở đầu để trích xuất từ khóa tìm kiếm sạch
                clean_query = re.sub(r"^(cho tôi xem ảnh|cho xem ảnh|xem ảnh|tìm ảnh|tìm hình ảnh|tìm kiếm ảnh|hình ảnh|xem hình|tìm hình|cho xem)\s*(về)?\s*", "", raw_q, flags=re.I).strip()
                if not clean_query:
                    clean_query = raw_q
                await self.search_web_image(
                    query=clean_query,
                    image_url=result.get("image_url"),
                    caption=result.get("caption") or resp_text,
                    entity_name=result.get("entity_name"),
                    subtitle=result.get("scientific_name"),
                    summary=result.get("summary"),
                    facts=result.get("facts"),
                    english_keyword=result.get("english_keyword"),
                    response_text=resp_text
                )

        elif action == "PLAY_MEDIA":
            title = result.get("title") or "Bài hát"
            artist = result.get("artist") or "Ca sĩ"
            state = str(result.get("state") or "playing").lower()
            audio_url = result.get("audio_url", None)
            await self.play_media(title=title, artist=artist, state=state, audio_url=audio_url, response_text=resp_text)

        elif action == "SMART_HOME":
            devices = result.get("devices", [
                {"name": "Đèn phòng khách", "status": "ON"},
                {"name": "Máy lạnh", "status": "24°C"}
            ])
            await self.update_smart_home(devices=devices, response_text=resp_text)

        elif action == "SYSTEM":
            state = result.get("state")
            if state is not None:
                await self.set_state(state, text=resp_text)
            else:
                await self.ai_speak(resp_text)

        elif action == "SHOW_WEATHER":
            city_query = result.get("query") or ""
            weather_text = await self.generate_weather_response(user_text, city_query)
            await self.ai_speak(weather_text)

        elif action == "GET_TIME":
            from datetime import datetime
            now_str = datetime.now().strftime("%H:%M")
            await self.ai_speak(f"Bây giờ là {now_str}.")

        elif action == "GET_DATE":
            from datetime import datetime
            weekdays = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
            now = datetime.now()
            day_name = weekdays[now.weekday()]
            date_str = now.strftime(f"{day_name}, ngày %d/%m/%Y")
            await self.ai_speak(f"Hôm nay là {date_str}.")

        elif action == "GET_CALENDAR":
            query_str = user_text or result.get("query") or ""
            loop = asyncio.get_running_loop()
            if get_calendar_service:
                cal_service = get_calendar_service()
                payload = await loop.run_in_executor(None, cal_service.get_schedule_payload, query_str)
            else:
                payload = {
                    "action": "GET_CALENDAR",
                    "date_label": "Lịch trình",
                    "events": [],
                    "count": 0,
                    "response_text": "Chưa kết nối được với dịch vụ lịch trình."
                }
            self.current_state = 1
            self.current_sub_state = "speaking"
            await self.broadcast(payload)
            result["response_text"] = payload.get("response_text", "")
            print(f"[-> Action GET_CALENDAR] Lịch: {payload.get('date_label')} ({payload.get('count')} sự kiện) - '{payload.get('response_text')}'")
            if self.tts and result["response_text"]:
                self.tts.speak(result["response_text"], wait=False, on_finish=self._create_tts_finish_callback())

        print("[✦ SẴN SÀNG] Đang chờ từ khóa 'Hey Mirror' tiếp theo...\n")
        return result

    async def stream_ai_story(self, prompt: str):
        """
        Kể chuyện & Hội thoại trực tuyến (Full End-to-End Streaming):
        1. Bắn ngay STREAM_START mở bong bóng AI trên gương trong 0.05s.
        2. Kích hoạt TTSService.start_streaming_speech() ở chế độ đón từng câu.
        3. Nhận từng chunk từ Gemini Stream -> Bắn STREAM_CHUNK hiển thị chữ trực tiếp.
        4. Tích lũy đủ câu -> feed_sentence() để loa bắt đầu kể chuyện ngay sau ~0.8s!
        5. Khi hoàn tất -> finish_streaming() và bắn STREAM_FINISH.
        """
        self.current_state = 1
        self.current_sub_state = "speaking"

        await self.broadcast({"action": "STREAM_START"})

        if self.tts:
            self.tts.start_streaming_speech(on_finish=self._create_tts_finish_callback())

        loop = asyncio.get_running_loop()
        sentence_buffer = ""
        full_text = ""
        chunk_queue = asyncio.Queue()

        def _producer():
            try:
                for ch in self.ai.stream_response(prompt):
                    asyncio.run_coroutine_threadsafe(chunk_queue.put(ch), loop).result()
            except Exception as ex:
                print(f"[!] Lỗi stream generator: {ex}")
            finally:
                asyncio.run_coroutine_threadsafe(chunk_queue.put(None), loop)

        threading.Thread(target=_producer, daemon=True).start()

        try:
            while True:
                chunk = await chunk_queue.get()
                if chunk is None:
                    break

                full_text += chunk
                sentence_buffer += chunk

                await self.broadcast({
                    "action": "STREAM_CHUNK",
                    "chunk": chunk
                })

                # Tách câu khi gặp dấu chấm câu và đủ độ dài (>= 15 ký tự)
                match = re.search(r'([.!?;\n]+)\s*', sentence_buffer)
                if match:
                    end_idx = match.end()
                    sentence = sentence_buffer[:end_idx].strip()
                    sentence_buffer = sentence_buffer[end_idx:]
                    if sentence and len(sentence) >= 6:
                        if self.tts:
                            self.tts.feed_sentence(sentence)

            if sentence_buffer.strip():
                if self.tts:
                    self.tts.feed_sentence(sentence_buffer.strip())

        except Exception as e:
            print(f"[!] Lỗi trong quá trình stream truyện: {e}")
        finally:
            if self.tts:
                self.tts.finish_streaming()
            await self.broadcast({"action": "STREAM_FINISH"})
            print(f"[-> Action STREAM_STORY] Đã stream xong câu chuyện ({len(full_text)} ký tự)\n")
            return {"action": "NONE", "response_text": full_text}
