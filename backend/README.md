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
| `services/photo_gesture.py`, `services/palm_detector.py`, `services/mediapipe_gesture.py` | Nhận bàn tay và 21 khớp bằng MediaPipe ONNX CPU, giữ vùng giữa/rìa để chụp/hủy |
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

Các mixin chưa phải các service độc lập; chúng vẫn gọi chức năng khác qua
instance dùng chung. Sau bước tách cấu trúc, nhóm sửa điều phối đã thêm
`RequestSession`/`SpeechSession`, hủy theo yêu cầu và sự kiện vòng đời TTS.
Chi tiết giao thức, giới hạn và kiểm chứng:
[báo cáo sửa điều phối 18/11/2026](../reports/2026-11-18-orchestration-fixes.md).

Khi cần mock dependency trong kiểm thử, patch tại module sử dụng dependency
(ví dụ `backend.controllers.microphone_controller.RealMicrophone`).

## Kiểm tra hồi quy không dùng phần cứng/API

Chụp ảnh hỗ trợ bàn tay xòe giữ 3 giây ở vùng giữa để xác nhận chụp, hoặc ở
vùng rìa để hủy. Dùng lại luồng camera frontend, không mở thêm camera. Mặc định
dùng MediaPipe Palm + Hand Landmark ONNX của OpenCV Zoo; ảnh giữ tỷ lệ, cạnh dài
tối đa 640 px. Tay xòe được xác nhận từ 21 khớp. Model ONNX đã kèm repo; cài
`requirements-gesture.txt` nếu chưa có OpenCV/ONNX Runtime. Cấu hình
`PHOTO_GESTURE_*` trong `.env.example`. Confidence mặc định 0,60. Điều kiện
duỗi ngón được nới nhẹ nhưng vẫn yêu cầu đủ năm ngón và giữ liên tục 3 giây.
Box bất thường bị lọc và cần 3 frame ổn định trước khi tính thời gian giữ.
Mô tả model hiện tại nằm ở [NOTICE-MEDIAPIPE](../models/gesture/NOTICE-MEDIAPIPE.md).
Bộ test camera dùng
`.MMenv/bin/python scripts/test_palm_camera.py`, xem `http://127.0.0.1:8090`
qua SSH tunnel. Camera luôn giữ trọn khung ngang: màn hình dọc chừa khoảng
đen trên/dưới, màn hình ngang cùng tỷ lệ sẽ phủ hết. Ảnh lưu giữ nguyên khung
camera, không xoay hoặc cắt hai bên. HUD và vùng chụp/hủy bám đúng vùng ảnh,
không tính khoảng đen. Viewer vẽ tất cả bàn tay,
21 điểm khớp và box xanh cho tay xòe, vàng cho tay khác. Confidence là độ tin cậy
có bàn tay; nhận tay xòe dùng góc khớp, không phải classifier học riêng.

Chạy tại thư mục gốc dự án, trong môi trường đã cài dependencies backend:

```bash
.MMenv/bin/python -m pip check
.MMenv/bin/python -B -m unittest discover -s test/backend -v
node --test test/frontend/*.cjs
```

Nếu thiếu thư viện, cài bằng `.MMenv/bin/python -m pip install -r requirements-core.txt`.
Dùng Python của `.MMenv` ngay cả khi chưa activate môi trường; `python3` hệ thống
có thể thiếu SDK/HTTP/lịch/TTS và làm các test lỗi trước khi kiểm tra hành vi.
Test chụp ảnh cục bộ tự đặt `PHOTO_SHARE_MODE=local`; test R2 chọn chế độ riêng,
không dùng cấu hình chia sẻ ảnh cá nhân từ `.env`.

Các kiểm tra dùng thiết bị, AI và network transport giả lập. Chúng không thay
thế kiểm thử thực tế với camera/micro/loa.

## Nhóm sửa tính đúng đắn 18/11/2026

Đã bổ sung `ai/intent_policy.py` để kiểm tra ý định, `utils/dates.py` để dùng
chung ngày/timezone, `services/photo_session.py` để quản lý phiên chụp và
`hardware/volume_control.py` để xác nhận thay đổi âm lượng hệ thống.

Lịch dùng `icalendar`/`recurring-ical-events` trong `requirements.txt`. Cập nhật
backend/frontend cùng nhau vì chụp ảnh cần mã phiên, client sở hữu và xác nhận
lưu. Xem [báo cáo BM-04…BM-09](../reports/2026-11-18-correctness-fixes.md) để biết
phạm vi, giao thức, dependencies đã kiểm chứng và giới hạn còn lại.

## Nhóm khép nhánh lỗi 18/11/2026

Backend cần Python 3.11+; `utils/execution.py` quản lý deadline, worker có giới
hạn và circuit breaker. Proxy nhạc nằm trong `transport/music_stream.py`,
cache được xác minh ở `services/music_cache.py`, so khớp metadata tại
`services/music_catalog.py`.

`requirements.txt` khai báo SDK/HTTP/TTS dùng cho các API timeout đã kiểm tra.
`ffprobe` là công cụ hệ thống để xác minh trước khi promote cache nhạc; thiếu
công cụ thì stream vẫn có thể chạy nhưng không ghi cache hoàn chỉnh. Cấu hình
thời gian và `MEDIA_PUBLIC_BASE_URL` có trong `.env.example`. Client có thể đặt
`mediaHttpUrl` cho proxy công khai; cần cập nhật cả frontend/backend.

Xem [báo cáo BM-11/BM-13/BM-14](../reports/2026-11-18-error-paths-and-media-fixes.md)
để biết giao thức player, kiểm thử, các mặc định và giới hạn vận hành.

## Kiểm soát truy cập, vận hành và bảo trì (nhóm 5–7)

Cập nhật cả backend và MMM-StateControl. WebSocket/HTTP mặc định chỉ bind
loopback; mở LAN điều khiển cần token và origin allowlist. Link ảnh/QR có chữ ký,
không mở gallery cho người chỉ có link ảnh. Tạo QR hoàn toàn cục bộ.

- `config.py`: nạp `.env` ở gốc, ưu tiên environment; không còn lịch cá nhân mặc định.
- `transport/access.py`, `protocol.py`, `outbox.py`: policy, schema v1, giới hạn
  đầu vào, queue/client, snapshot và ACK. Camera/media giữ ID độc lập với hội thoại.
- `controllers/request_session.py`: `RuntimeState` là chủ sở hữu trạng thái;
  facade giữ property tương thích. `action_dispatcher.py` thực thi intent đã kiểm tra.
- `services/smart_home.py`: adapter mô phỏng hoặc HTTP cấu hình riêng có readback.
- `controllers/lifecycle.py`: watchdog mic, maintenance, shutdown; `tts.shutdown()`
  dừng worker. HTTP pages tách vào `transport/photo_pages.py`.
- `services/maintenance.py`, `telemetry.py`: TTL/quota, bảo vệ file đang dùng,
  trace tối đa 256 request và p50/p95. `/health` yêu cầu quyền điều khiển.

Cài core hoặc core + hardware bằng các manifest riêng. Constraints đã kiểm thử
cho Python 3.13/Linux aarch64 nằm ở gốc repo; preflight:
`.MMenv/bin/python -m backend.preflight`. Kiểm thử frontend chạy từng file:
`for suite in test/frontend/*.cjs; do node "$suite" || exit 1; done`.
Workflow offline ở `.github/workflows/backend-offline.yaml`; chưa chạy trên GitHub.

Chi tiết cấu hình, service mẫu, chính sách cache/ảnh, contract IoT, phép đo Pi và
giới hạn kiểm chứng: [deploy/README.md](../deploy/README.md) và
[báo cáo nhóm 5–7](../reports/2026-11-18-security-operations-and-maintenance.md).

Tra cứu nhạc đã chuyển sang xếp hạng tên rút gọn/lỗi gõ nhẹ, nhận tên nghệ sĩ
ngắn/hát chung và giữ nguyên thông tin phiên bản. Bản local thiếu ca sĩ có thể
được mở với thông báo chưa xác nhận nghệ sĩ. Online xét metadata 10 kết quả rồi
mới lấy một nguồn audio. Xem [báo cáo tìm nhạc linh hoạt](../reports/2026-11-18-flexible-music-search.md).

## Dashboard cá nhân trên PC

Xem [báo cáo bàn giao PC–Pi](../reports/2026-11-21-dashboard-pc-pi-handoff.md)
để biết phạm vi dashboard, hợp đồng API v1 và cấu hình Pi. Đồng bộ outbound mặc
định tắt cho đến khi có `DASHBOARD_SERVER_URL`. Worker chia sẻ ảnh R2 độc lập
dashboard; cài `requirements-photo-share.txt` và cấu hình khóa trước khi bật.

### Dashboard telemetry and calendar refresh

`DASHBOARD_SYNC_INTERVAL=1` sends telemetry approximately once per second on a
healthy connection (slow requests are not queued). `DASHBOARD_CALENDAR_INTERVAL=60`
checks the PC calendar at startup and every 60 seconds after a successful check.
Normal calendar questions use the local replica. “Cập nhật lịch”, “làm mới lịch”,
“đồng bộ lịch”, and “tải lại lịch” force a check immediately; failures preserve cache.
These commands synchronize the PC's current calendar; they do not themselves force
PC upstream iCal feeds to refresh.

The exchange request adds boolean `calendar.check_updates`. PC servers must return
`calendar_bundle: null` when false; when true, compare `applied_revision` and
`applied_sha256` and return the bundle only if needed. Continue recording telemetry
and ACK on every exchange, including when this flag is false. Treat a missing flag
as true for older Pi clients. Older servers that ignore the flag may still transfer
calendar data every second; the Pi ignores unsolicited bundles between checks, but
this does not save bandwidth until the server implements the flag. Allow the new
field in strict request schemas and accommodate one telemetry request per second.

Restart the Pi backend after changing `.env`. No hardware/service restart is
performed automatically by this change.
