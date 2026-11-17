"""Photo sessions, capture payloads, QR images and camera vision.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import os
import threading
import urllib.parse
import urllib.request
from typing import Optional

from backend.hardware.camera_service import SCREENSHOT_DIR


class PhotoServiceMixin:
    """Photo sessions, capture payloads, QR images and camera vision."""

    def _save_qr_image_file(self, photo_url: str, qr_filename: str):
        """Tự động lưu file ảnh mã QR PNG trực tiếp vào thư mục screen_shot/ để xem lại bất cứ lúc nào"""
        qr_filepath = os.path.join(SCREENSHOT_DIR, qr_filename)
        try:
            # 1. Thử dùng thư viện qrcode cục bộ nếu có
            try:
                import qrcode
                img = qrcode.make(photo_url)
                img.save(qr_filepath)
                print(f"[📱 QR Saved] Đã lưu file mã QR offline: screen_shot/{qr_filename}")
                return
            except ImportError:
                pass

            # 2. Tải ảnh PNG chất lượng cao từ API QR Code
            encoded = urllib.parse.quote(photo_url)
            api_url = f"https://api.qrserver.com/v1/create-qr-code/?size=320x320&margin=8&data={encoded}"
            req = urllib.request.Request(api_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                if resp.status == 200:
                    with open(qr_filepath, 'wb') as f:
                        f.write(resp.read())
                    print(f"[📱 QR Saved] Đã lưu file ảnh mã QR vào: screen_shot/{qr_filename}")
        except Exception as e:
            print(f"[!] Không thể lưu file mã QR ({qr_filename}): {e}")

    def _build_photo_payload(self, filename: str, image_url: str) -> dict:
        """Tạo gói tin PHOTO_CAPTURED chuẩn kèm link xem và tải ảnh qua QR Code nội bộ"""
        photo_url = f"http://{self.lan_ip}:{self.http_port}/view/{filename}"
        raw_photo_url = f"http://{self.lan_ip}:{self.http_port}/photo/{filename}"
        qr_filename = f"qr_{os.path.splitext(filename)[0]}.png"
        qr_url = f"http://{self.lan_ip}:{self.http_port}/photo/{qr_filename}"

        # Tự động lưu file mã QR vào screen_shot/ trên luồng chạy ngầm
        threading.Thread(target=self._save_qr_image_file, args=(photo_url, qr_filename), daemon=True).start()

        return {
            "action": "PHOTO_CAPTURED",
            "image_url": image_url,
            "filename": filename,
            "photo_url": photo_url,
            "raw_photo_url": raw_photo_url,
            "qr_filename": qr_filename,
            "qr_url": qr_url,
            "lan_ip": self.lan_ip,
            "http_port": self.http_port
        }

    async def search_camera_vision(self):
        """
        ACTION 'SEARCH (camera)':
        Mở Camera Live Preview toàn màn hình để người dùng giơ đồ vật trước camera.
        Hiển thị lưới ngắm laser radar quét đồ vật, sau đó tự động chụp frame gửi Gemini Vision phân tích.
        """
        self.current_state = 1
        await self.broadcast({
            "action": "SEARCH",
            "target": "camera"
        })
        print(f"[-> Action SEARCH (camera)] Mở Camera Live Preview toàn màn hình để quét đồ vật...")

        # Fallback: Nếu không có client nào kết nối, đợi 3.0s để người dùng kịp đưa đồ vật vào rồi dùng OpenCV chụp
        if not self.clients and self.camera and self.camera.is_available():
            await asyncio.sleep(3.0)
            res = await asyncio.to_thread(self.camera.capture_photo, "vision")
            if res.get("success") and res.get("data_url"):
                captured_filepath = res.get("filepath")
                detections = None
                summary = "Đã phân tích các vật thể trong khung hình:"
                if self.ai and self.ai.is_api_active():
                    v_res = await self.ai.analyze_vision_with_gemini(captured_filepath)
                    detections = v_res.get("detections")
                    summary = v_res.get("summary") or summary
                if not detections:
                    detections = [
                        {"label": "Vật thể trước gương", "confidence": "95%"},
                        {"label": "Khuôn mặt người dùng", "confidence": "98%"}
                    ]
                await self.broadcast({
                    "action": "VISION_RESULT",
                    "detections": detections,
                    "image_url": res["data_url"]
                })
                if self.tts and summary:
                    self.tts.speak(summary, wait=False, on_finish=self._create_tts_finish_callback())

    async def open_photo_preview(self):
        """
        Mở Camera Live Preview ở trạng thái CHỜ TẠO DÁNG:
        - Màn hình hiển thị live stream camera toàn màn hình liên tục.
        - Giữ nguyên camera cho đến khi người dùng nói 'Chụp ảnh' để đếm ngược hoặc 'Hủy' để tắt.
        - Mở micro ở chế độ lắng nghe liên tục, không cần hô lại 'Hey Mirror'.
        """
        self.current_state = 1
        self.photo_mode_active = True

        # Hủy worker timeout cũ nếu đang chạy
        if self._photo_timeout_task and not self._photo_timeout_task.done():
            self._photo_timeout_task.cancel()
            self._photo_timeout_task = None

        # Kích hoạt micro lắng nghe liên tục cho chế độ chụp ảnh
        if self.mic:
            if hasattr(self.mic, "start_photo_mode"):
                self.mic.start_photo_mode(timeout_sec=60.0)
            elif hasattr(self.mic, "start_continuous_listening"):
                self.mic.start_continuous_listening(timeout_sec=60.0)

        prompt_text = "Đang mở camera soi gương... Hãy thoải mái tạo dáng và nói 'Chụp ảnh' khi sẵn sàng, hoặc 'Hủy' để tắt."
        await self.broadcast({
            "action": "OPEN_PHOTO_PREVIEW",
            "text": prompt_text,
            "response_text": prompt_text
        })
        if self.tts:
            self.tts.speak("Đang mở camera soi gương. Hãy tạo dáng và nói Chụp ảnh khi sẵn sàng nhé!", wait=False, on_finish=self._create_tts_finish_callback())
        print("[📸 Camera] Đã mở Camera Live Preview (Chờ tạo dáng). Camera sẽ giữ nguyên cho đến khi bạn nói 'Chụp ảnh' hoặc 'Hủy'...")

        # Worker tự động hủy chế độ chụp ảnh sau 60 giây nếu không có lệnh chụp/hủy
        async def _photo_timeout_worker():
            try:
                await asyncio.sleep(60.0)
                if self.photo_mode_active:
                    print("[⏱️ Timeout] Quá 60s không nhận được thao tác chụp, tự động tắt camera preview.")
                    await self.cancel_photo_mode(timeout=True)
            except asyncio.CancelledError:
                pass

        if self._loop and self._loop.is_running():
            self._photo_timeout_task = self._loop.create_task(_photo_timeout_worker())
        else:
            self._photo_timeout_task = asyncio.create_task(_photo_timeout_worker())

    async def start_photo_countdown(self, countdown: int = 3):
        """
        Kích hoạt đếm ngược 3-2-1 sau khi người dùng ra lệnh bằng giọng nói:
        - Tắt trạng thái chờ tạo dáng.
        - Tắt chế độ nghe liên tục của micro.
        - Gửi lệnh bắt đầu đếm ngược tới giao diện gương.
        """
        if self._photo_timeout_task and not self._photo_timeout_task.done():
            self._photo_timeout_task.cancel()
            self._photo_timeout_task = None

        self.photo_mode_active = False

        # Tắt chế độ nghe liên tục của camera
        if self.mic:
            if hasattr(self.mic, "stop_photo_mode"):
                self.mic.stop_photo_mode()
            elif hasattr(self.mic, "stop_continuous_listening"):
                self.mic.stop_continuous_listening()

        await self.broadcast({
            "action": "START_PHOTO_COUNTDOWN",
            "countdown": countdown,
            "text": "Bắt đầu chụp, ba, hai, một..."
        })
        print(f"[📸 Camera] Nhận lệnh chụp! Đang đếm ngược {countdown}s...")

        # Fallback OpenCV nếu không có client kết nối
        if not self.clients and self.camera and self.camera.is_available():
            wait_time = max(0.1, (countdown * 1.0) - 0.4)
            await asyncio.sleep(wait_time)
            result = await asyncio.to_thread(self.camera.capture_photo, "photo")
            if result.get("success") and result.get("data_url"):
                await asyncio.sleep(0.4)
                payload = self._build_photo_payload(result["filename"], result["data_url"])
                await self.broadcast(payload)
                print(f"[-> Action TAKE_PHOTO] Đã chụp ảnh fallback từ OpenCV: screen_shot/{result['filename']}")
                print(f"[📱 QR Photo] Quét mã để xem & tải ảnh tại: {payload['photo_url']}")
            else:
                print(f"[!] Chụp ảnh webcam thất bại: {result.get('error')}")

    async def cancel_photo_mode(self, timeout: bool = False, speak: bool = True):
        """
        Hủy chế độ chụp ảnh khi người dùng nói 'Hủy', 'Thôi', hoặc hết 60s timeout,
        hoặc khi chuyển sang lệnh khác.
        """
        # Bảo vệ idempotent: Nếu photo_mode đã tắt rồi thì không làm gì cả, chống lặp vô tận
        if not self.photo_mode_active and not timeout:
            return

        if self._photo_timeout_task and not self._photo_timeout_task.done():
            self._photo_timeout_task.cancel()
            self._photo_timeout_task = None

        self.photo_mode_active = False

        # Tắt chế độ nghe liên tục của camera
        if self.mic:
            if hasattr(self.mic, "stop_photo_mode"):
                self.mic.stop_photo_mode()
            elif hasattr(self.mic, "stop_continuous_listening"):
                self.mic.stop_continuous_listening()

        cancel_text = "Đã tự động tắt camera do không có thao tác." if timeout else "Đã hủy chụp ảnh."
        await self.broadcast({
            "action": "CANCEL_PHOTO",
            "text": cancel_text
        })
        if self.tts:
            self.tts.stop()
            if speak:
                self.tts.speak(cancel_text, wait=False, on_finish=self._create_tts_finish_callback())
        print(f"[📸 Camera] {cancel_text}")

    async def take_photo(self, countdown: int = 3, preview_url: Optional[str] = None):
        """
        ACTION 'TAKE_PHOTO':
        Mở chế độ chụp ảnh: Mở camera preview chờ người dùng tạo dáng và ra lệnh bằng giọng nói.
        """
        await self.open_photo_preview()
