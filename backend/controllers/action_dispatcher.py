"""Validated action execution, independent of input routing and story production."""
import asyncio
import re
from backend.services.holiday_service import holiday_result
from backend.utils.dates import local_now, parse_target_date
from backend.utils.execution import run_blocking, setting
from backend.services.calendar_service import get_calendar_service

class ActionDispatcherMixin:
    async def dispatch_action(self, result, user_text=""):
        action = result.get('action', 'NONE').upper()
        resp_text = result.get('response_text', '')
        query = result.get('query', '')
        if action in ('GET_DATE', 'COUNTDOWN_HOLIDAY') and result.get('holiday_id'):
            result.update(holiday_result(result))
            await self.ai_speak(result['response_text'])

        elif action == 'NONE':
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
            title = result.get("title") or ""
            artist = result.get("artist") or ""
            state = str(result.get("state") or "playing").lower()
            await self.play_media(title=title, artist=artist, state=state)

        elif action == "SMART_HOME":
            devices = result['devices']
            outcome = await self.update_smart_home(devices=devices, response_text=resp_text)
            result.update(outcome)

        elif action == "SYSTEM":
            state = result.get("state")
            if state is not None:
                await self.set_state(state, text=resp_text)
            elif result.get('volume') is not None or result.get('volume_delta') is not None:
                outcome = await run_blocking(self.volume_control.change, key='volume', timeout=10,
                    volume=result.get('volume'), delta=result.get('volume_delta'))
                self._ensure_current_request()
                await self.broadcast({'action': 'VOLUME_RESULT', **outcome})
                await self.ai_speak(f"Âm lượng hệ thống tại gương hiện là {round(outcome['volume'] * 100)} phần trăm."
                                    if outcome.get('success') else 'Không thể xác nhận thay đổi âm lượng hệ thống tại gương.')

        elif action == "SHOW_WEATHER":
            city_query = result.get("query") or ""
            weather = await self.get_weather_payload(user_text, city_query)
            self._ensure_current_request()
            await self.broadcast(weather)
            await self.ai_speak(weather['response_text'])

        elif action == "GET_TIME":
            now_str = local_now().strftime("%H:%M")
            await self.ai_speak(f"Bây giờ là {now_str}.")

        elif action == "GET_DATE":
            weekdays = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
            try:
                target, label = parse_target_date(query or user_text)
                await self.ai_speak(f"{label} là {weekdays[target.weekday()]}, ngày {target:%d/%m/%Y}.")
            except ValueError:
                await self.ai_speak('Ngày bạn yêu cầu không hợp lệ. Bạn kiểm tra lại nhé.')

        elif action == "REFRESH_CALENDAR":
            agent = getattr(self, '_dashboard_agent', None)
            if agent is None:
                message = 'Chưa bật kết nối lịch với máy chủ, tôi chưa thể làm mới lịch.'
                success = False
            else:
                try:
                    await agent.refresh_calendar()
                    self._ensure_current_request()
                    message = 'Đã đồng bộ lịch với máy chủ.'
                    success = True
                except Exception:
                    message = 'Chưa cập nhật được lịch từ máy chủ. Tôi vẫn giữ dữ liệu lịch đã lưu.'
                    success = False
            self._ensure_current_request()
            result.update(success=success, response_text=message)
            await self.ai_speak(message)

        elif action == "GET_CALENDAR":
            query_str = user_text or result.get("query") or ""
            loop = asyncio.get_running_loop()
            if get_calendar_service:
                def get_schedule():
                    return get_calendar_service().get_schedule_payload(query_str)
                payload = await run_blocking(get_schedule, key='calendar', timeout=setting('CALENDAR_TIMEOUT', 10))
            else:
                payload = {
                    "action": "GET_CALENDAR",
                    "date_label": "Lịch trình",
                    "events": [],
                    "count": 0,
                    "response_text": "Chưa kết nối được với dịch vụ lịch trình."
                }
            self._ensure_current_request()
            self.current_state = 1
            self.current_sub_state = "speaking"
            await self.broadcast(payload)
            result["response_text"] = payload.get("response_text", "")
            print(f"[-> Action GET_CALENDAR] Lịch: {payload.get('date_label')} ({payload.get('count')} sự kiện) - '{payload.get('response_text')}'")
            if self.tts and result["response_text"]:
                await self._speak_response(result["response_text"])

        return result
