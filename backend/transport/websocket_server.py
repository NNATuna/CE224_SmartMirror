"""WebSocket connections, broadcasts and server lifecycle.

Methods operate on the shared MirrorBackend instance; construction and state
ownership remain in mirror_server.py during this structural extraction.
"""

import asyncio
import base64
from datetime import datetime
import json
import os

import websockets

from backend.hardware.camera_service import SCREENSHOT_DIR


class WebSocketServerMixin:
    """WebSocket connections, broadcasts and server lifecycle."""

    async def _handle_connection(self, websocket):
        self.clients.add(websocket)
        try:
            client_ip = websocket.remote_address[0] if websocket.remote_address else "unknown"
        except Exception:
            client_ip = "unknown"
        print(f"[+] MagicMirror đã kết nối thành công từ: {client_ip}")

        # Gửi trạng thái hiện tại ngay khi client kết nối
        try:
            await websocket.send(json.dumps({
                "state": self.current_state,
                "subState": self.current_sub_state
            }, ensure_ascii=False))
        except Exception:
            pass

        try:
            async for message in websocket:
                try:
                    data = json.loads(message)
                    act = data.get("action") or data.get("type")
                    if act == "CLIENT_PHOTO_CAPTURED":
                        self.photo_mode_active = False
                        if self._photo_timeout_task and not self._photo_timeout_task.done():
                            self._photo_timeout_task.cancel()
                            self._photo_timeout_task = None
                        if self.mic and hasattr(self.mic, "stop_photo_mode"):
                            self.mic.stop_photo_mode()

                        data_url = data.get("data_url")
                        if data_url and "," in data_url:
                            try:
                                header, encoded = data_url.split(",", 1)
                                img_bytes = base64.b64decode(encoded)
                                now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
                                filename = f"photo_{now_str}.jpg"
                                filepath = os.path.join(SCREENSHOT_DIR, filename)
                                with open(filepath, "wb") as f:
                                    f.write(img_bytes)
                                print(f"[📸 Camera] Đã nhận và lưu ảnh từ live preview vào: screen_shot/{filename}")
                                payload = self._build_photo_payload(filename, data_url)
                                await self.broadcast(payload)
                                print(f"[📱 QR Photo] Quét mã để xem & tải ảnh tại: {payload['photo_url']}")
                            except Exception as ex:
                                print(f"[!] Lỗi ghi file ảnh từ client: {ex}")

                    elif act == "TRIGGER_BACKEND_CAPTURE":
                        self.photo_mode_active = False
                        if self._photo_timeout_task and not self._photo_timeout_task.done():
                            self._photo_timeout_task.cancel()
                            self._photo_timeout_task = None
                        if self.mic and hasattr(self.mic, "stop_photo_mode"):
                            self.mic.stop_photo_mode()
                        if self.camera:
                            result = await asyncio.to_thread(self.camera.capture_photo, "photo")
                            if result.get("success") and result.get("data_url"):
                                payload = self._build_photo_payload(result["filename"], result["data_url"])
                                await self.broadcast(payload)
                                print(f"[📸 Camera] Đã chụp ảnh thành công từ OpenCV: screen_shot/{result['filename']}")
                                print(f"[📱 QR Photo] Quét mã để xem & tải ảnh tại: {payload['photo_url']}")
                            else:
                                print(f"[!] Chụp ảnh OpenCV thất bại: {result.get('error')}")

                    elif act == "TRIGGER_BACKEND_VISION":
                        await self.search_camera_vision()

                    elif act == "CLIENT_VISION_FRAME":
                        data_url = data.get("data_url")
                        if data_url and "," in data_url:
                            try:
                                header, encoded = data_url.split(",", 1)
                                img_bytes = base64.b64decode(encoded)
                                filepath = os.path.join(SCREENSHOT_DIR, "vision_frame.jpg")
                                with open(filepath, "wb") as f:
                                    f.write(img_bytes)
                                print(f"[👁️ Vision AI] Đã nhận frame từ camera live preview, đang phân tích qua Gemini Vision...")

                                detections = None
                                summary = "Đã phân tích các vật thể trong khung hình:"
                                if self.ai and self.ai.is_api_active():
                                    v_res = await self.ai.analyze_vision_with_gemini(filepath)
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
                                    "image_url": data_url
                                })
                                if self.tts and summary:
                                    self.tts.speak(summary, wait=False, on_finish=self._create_tts_finish_callback())
                            except Exception as ex:
                                print(f"[!] Lỗi phân tích vision từ client: {ex}")

                    elif act == "CANCEL_PHOTO":
                        if self.photo_mode_active:
                            await self.cancel_photo_mode(speak=False)
                    elif act in ("STOP_SPEAKING", "INTERRUPT", "STOP_TTS"):
                        await self.stop_speaking()
                    else:
                        print(f"[<- Client]: {data}")
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            self.clients.discard(websocket)
            print(f"[-] Client {client_ip} đã ngắt kết nối.")

    async def start_server(self):
        """Khởi động WebSocket Server và Photo HTTP Server bất đồng bộ"""
        self._loop = asyncio.get_running_loop()
        self.server = await websockets.serve(self._handle_connection, self.host, self.port)
        await self.start_photo_http_server()
        print("==================================================================")
        print(f"[+] Python Mirror Backend Server đang chạy tại ws://{self.host}:{self.port}")
        print(f"[+] Photo QR Download Server đang chạy tại http://{self.lan_ip}:{self.http_port}")
        print("    Đang lắng nghe kết nối từ MagicMirror (MMM-StateControl)...")
        print("==================================================================")

    async def stop_server(self):
        """Đóng an toàn tất cả các máy chủ WebSocket và HTTP"""
        if self._http_runner:
            try:
                await self._http_runner.cleanup()
            except Exception:
                pass
        if self.server:
            try:
                self.server.close()
                await self.server.wait_closed()
            except Exception:
                pass

    async def broadcast(self, payload: dict):
        """Gửi gói tin JSON tới tất cả các màn hình gương đang kết nối"""
        is_amp = payload.get("type") == "amplitude"
        act = payload.get("action") or payload.get("state")
        if not self.clients:
            if not is_amp:
                print(f"[⚠️ WebSocket] Chưa có màn hình MagicMirror nào kết nối (ws://0.0.0.0:{self.port}) để nhận '{act}'! (0 client)")
            return
        if not is_amp and act:
            print(f"[📡 WebSocket ➔ MagicMirror] Đã gửi lệnh '{act}' tới {len(self.clients)} màn hình gương.")
        message = json.dumps(payload, ensure_ascii=False)
        for client in list(self.clients):
            try:
                await client.send(message)
            except Exception:
                pass
