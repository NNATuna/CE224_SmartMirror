"""User prompt routing and streamed stories.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import re
import queue
import threading
import time
from typing import Any, Dict

from backend.controllers.request_session import RequestSession, current_request
from backend.ai.intent_policy import validate_intent, safe_reply, is_negated
from backend.utils.execution import Deadline, current_deadline, setting, WorkTimeout, ServiceBusy
from contextvars import copy_context
from backend.utils.text import _remove_vietnamese_accents


from backend.controllers.action_dispatcher import ActionDispatcherMixin


class ConversationControllerMixin(ActionDispatcherMixin):
    """User prompt routing and streamed stories."""

    def _trace(self, stage, error=None):
        metrics = getattr(self, 'metrics', None)
        request = current_request.get() or getattr(self, '_request', None)
        if metrics and request: metrics.mark(request.request_id, stage, error)

    async def handle_user_prompt(self, user_text: str, stt_latency: float = 0.0, voice_started=None, voice_endpoint=None) -> Dict[str, Any]:
        story = re.search(r'\bke (?:chuyen|truyen|mot cau chuyen|cho toi|ve)\b', _remove_vietnamese_accents(user_text.lower())) and not is_negated(user_text)
        timeout = setting('STORY_TIMEOUT', 180) if story else None
        return await self._run_request(lambda: self._handle_user_prompt(user_text, stt_latency), timeout=timeout,
                                       voice_started=voice_started, voice_endpoint=voice_endpoint)

    async def _run_request(self, operation, timeout=None, voice_started=None, voice_endpoint=None):
        # Own a child task so interruption never cancels the console/WS/mic caller.
        self._cancel_current_request()
        session = RequestSession()
        session.deadline = Deadline(timeout or setting('REQUEST_TIMEOUT', 45), current_deadline.get())
        self._request = session
        if hasattr(self, 'metrics'):
            self.metrics.mark(session.request_id, 'request_start')
            if voice_started is not None:
                self.metrics.mark(session.request_id, 'voice_start', timestamp=voice_started)
            if voice_endpoint is not None:
                self.metrics.mark(session.request_id, 'endpoint', timestamp=voice_endpoint)
            if voice_started is not None or voice_endpoint is not None:
                self.metrics.mark(session.request_id, 'stt_complete')

        async def run():
            token = current_request.set(session)
            timing = current_deadline.set(session.deadline)
            try:
                return await operation()
            finally:
                current_deadline.reset(timing)
                current_request.reset(token)

        async def failure(reason):
            if hasattr(self, 'metrics'): self.metrics.mark(session.request_id, 'request_failed', reason)
            session.cancelled.set()
            session.task.cancel()
            if self._request is not session:
                return {'action': 'CANCELLED', 'request_id': session.request_id}
            self._cancel_current_request()
            if self.photo_mode_active:
                await self.cancel_photo_mode(speak=False)
            self.current_sub_state = 'idle'
            payload = {'action': 'REQUEST_FAILED', 'request_id': session.request_id, 'subState': 'idle',
                       'reason': reason, 'response_text': 'Chưa thể xử lý yêu cầu lúc này. Bạn thử lại sau nhé.'}
            await self.broadcast(payload)
            await self.resume_music_after_voice()
            return payload

        session.task = asyncio.create_task(run())
        session.task.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)
        cancellation = asyncio.create_task(session.cancellation_signal.wait())
        try:
            done, _ = await asyncio.wait({session.task, cancellation}, timeout=session.deadline.remaining(),
                                         return_when=asyncio.FIRST_COMPLETED)
            if session.cancelled.is_set():
                return {'action': 'CANCELLED', 'request_id': session.request_id}
            if session.task in done:
                return session.task.result()
            return await failure('timeout')
        except (WorkTimeout, ServiceBusy):
            return await failure('timeout')
        except asyncio.CancelledError:
            if session.cancelled.is_set():
                return {"action": "CANCELLED", "request_id": session.request_id}
            session.cancelled.set()
            session.task.cancel()
            if self._request is session:
                self._speech_id = None
                if self.tts:
                    self.tts.stop()
            raise
        except Exception as exc:
            print(f'[Request] Failed: {type(exc).__name__}')
            return await failure('service_error')
        finally:
            cancellation.cancel()
            if hasattr(self, 'metrics'):
                self.metrics.mark(session.request_id, 'request_cancelled' if session.cancelled.is_set() else 'routing_complete')

    async def _handle_user_prompt(self, user_text: str, stt_latency: float = 0.0) -> Dict[str, Any]:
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
        if norm_clean in stop_cmds:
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

        if is_story_intent and not is_negated(user_text) and self.ai and self.ai.is_api_active():
            print(f"[⚡ Streaming Story Engine] Phát hiện yêu cầu kể chuyện: '{user_text}'. Khởi chạy End-to-End Stream...")
            return await self.stream_ai_story(user_text)

        await self.ai_think(f"Đang xử lý: '{user_text}'")

        print(f"   🧠 [2/2: HYBRID NLU] Đang phân tích ý định (Fast-Path -> Groq LPU -> Gemini)...")
        t0 = time.perf_counter()
        result = await self.ai.process_user_input(user_text)
        self._ensure_current_request()
        validated = validate_intent(result, user_text)
        if validated is None:
            result = safe_reply('Kết quả phân tích yêu cầu không hợp lệ. Bạn nói lại giúp tôi nhé.')
        else:
            result.update(validated)
        self._trace('nlu_complete')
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
            print(f"  ⏱️ STT + NLU (chưa gồm thực thi/loa/UI): {total_time:.3f}s")
        else:
            print(f"  ⏱️ Độ trễ NLU xử lý        : {llm_latency:.3f}s ({tier_source})")
        print("═"*75 + "\n")

        await self.dispatch_action(result, user_text)
        self._trace('action_complete')
        print("[✦ SẴN SÀNG] Đang chờ từ khóa 'Hey Mirror' tiếp theo...\n")
        return result

    async def stream_ai_story(self, prompt: str):
        """Bound producer/chunk/audio queues and keep every result session-scoped."""
        if current_request.get() is None:
            # Public entry point used by console/tests also receives ownership.
            return await self._run_request(lambda: self.stream_ai_story(prompt), timeout=setting('STORY_TIMEOUT', 180))
        request = current_request.get()
        self._ensure_current_request()
        self.current_state = 1
        self.current_sub_state = "speaking"
        request.presentation = {'kind': 'story', 'text': '', 'status': 'streaming'}
        await self.broadcast({"action": "STREAM_START"})
        speech = await self._start_speech(streaming=True)
        chunks = queue.Queue(maxsize=8)
        stopped = threading.Event()
        if not hasattr(self, "_story_slots"):
            self._story_slots = threading.BoundedSemaphore(2)

        def put(item):
            while not stopped.is_set() and not request.cancelled.is_set():
                try:
                    chunks.put(item, timeout=0.05)
                    return True
                except queue.Full:
                    pass
            return False

        def produce():
            acquired = False
            iterator = None
            try:
                while not stopped.is_set() and not request.cancelled.is_set():
                    if self._story_slots.acquire(timeout=0.05):
                        acquired = True
                        break
                if not acquired:
                    return
                iterator = iter(self.ai.stream_response(prompt))
                while not stopped.is_set() and not request.cancelled.is_set():
                    try:
                        chunk = next(iterator)
                    except StopIteration:
                        break
                    if not put(("chunk", chunk)):
                        break
            except Exception as exc:
                put(("error", str(exc)))
            finally:
                if iterator is not None and hasattr(iterator, "close"):
                    try:
                        iterator.close()
                    except Exception:
                        pass
                if acquired:
                    self._story_slots.release()
                put(("end", None))

        producer_context = copy_context()
        threading.Thread(target=lambda: producer_context.run(produce), daemon=True).start()
        sentence_buffer = ""
        full_text = ""
        failed = False
        try:
            while True:
                self._ensure_current_request()
                try:
                    kind, chunk = await asyncio.to_thread(chunks.get, True, 0.1)
                except queue.Empty:
                    continue
                self._ensure_current_request()
                if kind == "end":
                    break
                if kind == "error":
                    failed = True
                    break
                full_text += chunk
                request.presentation['text'] = full_text[-32768:]
                sentence_buffer += chunk
                await self.broadcast({"action": "STREAM_CHUNK", "chunk": chunk})
                while True:
                    match = re.search(r'([.!?;\n]+)\s*', sentence_buffer)
                    if not match:
                        break
                    sentence = sentence_buffer[:match.end()].strip()
                    sentence_buffer = sentence_buffer[match.end():]
                    if sentence and self.tts and speech is not None:
                        await asyncio.to_thread(self.tts.feed_sentence, sentence, session=speech)
            if sentence_buffer.strip() and self.tts and speech is not None:
                await asyncio.to_thread(self.tts.feed_sentence, sentence_buffer.strip(), session=speech)
        except asyncio.CancelledError:
            if self.tts and speech is not None:
                self.tts.stop(session=speech)
            raise
        except Exception as exc:
            failed = True
            print(f"[!] Lỗi stream truyện: {exc}")
        finally:
            stopped.set()
        self._ensure_current_request()
        if self.tts and speech is not None:
            if failed:
                speech.failed = True
            self.tts.finish_streaming(session=speech)
        request.presentation['status'] = 'error' if failed else 'finished'
        await self.broadcast({"action": "STREAM_FINISH", "status": "error" if failed else "finished"})
        return {"action": "NONE", "response_text": full_text}
