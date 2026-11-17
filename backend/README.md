# Backend Smart Mirror

`app_main.py` vẫn là entry point. Các nơi gọi tiếp tục dùng:

```python
from backend.mirror_server import MirrorBackend
```

## Phân chia trách nhiệm

| Đường dẫn | Trách nhiệm |
| --- | --- |
| `mirror_server.py` | Khởi tạo thiết bị, AI, TTS và trạng thái dùng chung; ghép các nhóm chức năng |
| `controllers/conversation_controller.py` | Tiếp nhận câu lệnh, gọi NLU, thực thi action và stream truyện |
| `controllers/state_controller.py` | Trạng thái màn hình/trợ lý, timeout nghe, callback TTS và thông báo thiết bị |
| `controllers/microphone_controller.py` | Vòng đời micro, cầu nối callback và sự kiện wakeword |
| `transport/websocket_server.py` | Kết nối client, nhận sự kiện, broadcast, khởi động/dừng server |
| `transport/http_server.py` | HTTP ảnh, gallery và proxy nhạc |
| `services/photo_service.py` | Phiên chụp, đếm ngược, QR, payload ảnh và quét camera |
| `services/media_service.py` | Tìm nhạc local, trích xuất/tải nhạc, cache metadata và lệnh phát |
| `services/weather_service.py` | Địa điểm, dữ liệu thời tiết và câu trả lời |
| `services/image_search_service.py` | Tìm/xác thực ảnh web và bổ sung thẻ tri thức |
| `services/calendar_service.py` | Dịch vụ lịch hiện có |
| `paths.py` | Đường dẫn gốc dự án và kho nhạc, độc lập với vị trí file gọi |
| `utils/` | Phát hiện IP LAN và chuẩn hóa văn bản |
| `ai/`, `voice/`, `hardware/` | Các engine và driver hiện có |

## Quy ước sau bước tách file

Các nhóm được ghép bằng mixin: phương thức vẫn chạy trên **cùng một instance
`MirrorBackend`**. Không tạo bản sao trạng thái hoặc thiết bị trong từng nhóm.
Các module chức năng không import ngược `mirror_server.py` và không tự khởi
động server, micro hoặc API khi import.

Đây là bước tách cấu trúc, giữ nguyên chữ ký phương thức, payload WebSocket,
route HTTP và thuật toán hiện tại. Các mixin chưa phải các service độc lập;
chúng vẫn gọi chức năng khác qua instance dùng chung. Việc chuẩn hóa state,
hủy tác vụ và sửa lỗi nghiệp vụ được thực hiện ở các thay đổi tiếp theo.

Khi cần mock dependency trong kiểm thử, patch tại module sử dụng dependency
(ví dụ `backend.controllers.microphone_controller.RealMicrophone`).

## Kiểm tra hồi quy không dùng phần cứng/API

Chạy tại thư mục gốc dự án, trong môi trường đã cài dependencies backend:

```bash
.MMenv/bin/python -B -m unittest discover -s test/backend -v
```

Các kiểm tra dùng thiết bị, AI và network transport giả lập. Chúng không thay
thế kiểm thử thực tế với camera/micro/loa.
