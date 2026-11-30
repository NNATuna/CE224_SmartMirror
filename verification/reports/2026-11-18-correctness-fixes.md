# Sửa nhóm 3 — Tính đúng đắn

Ngày thực hiện: **18/11/2026**.

## 1. Phạm vi và kết quả

Đã sửa local **BM-04 đến BM-09**, giữ các bảo vệ điều phối của nhóm 2.
Kết quả cuối: **68/68 kiểm thử backend, 27/27 kiểm thử frontend đạt**.
Các ca dùng fixture, provider/camera/mixer giả lập; chưa thử thiết bị hoặc API thật.

Đã thêm dependencies lịch vào `requirements.txt` và cài trong `.MMenv` của dự
án để kiểm thử: **icalendar 7.3.0**, **recurring-ical-events 3.8.2**. Chưa
commit/push, chưa đổi `.env`, chưa khởi động lại backend/frontend đang chạy.

## 2. BM-04 — NLU chính xác hơn và kiểm tra trước thực thi

File chính: [intent_policy.py](../../backend/ai/intent_policy.py),
[gemini_router.py](../../backend/ai/gemini_router.py),
[conversation_controller.py](../../backend/controllers/conversation_controller.py),
[dates.py](../../backend/utils/dates.py).

- Thay các luật khớp chuỗi con rộng bằng mẫu rõ ràng. Câu mơ hồ chuyển sang
  provider; khi provider không khả dụng, trả lời chưa hiểu thay vì đoán thao tác.
- Phủ định không biến thành lệnh bật/tắt đối nghịch. “Đừng bật đèn phòng khách”
  không thực thi; “mở khóa cửa” có trạng thái `UNLOCKED`, “khóa cửa” là `LOCKED`.
- “Thời gian học ngày mai” đi tới lịch; “du lịch Đà Nẵng”, “quét nhà”, “camera
  là gì” không bị fast-path nhận nhầm thành lịch, Vision hay chụp ảnh.
- Kiểm tra action, loại dữ liệu, state, volume, target, countdown và danh sách
  thiết bị. Kết quả không hợp lệ bị loại ở provider và kiểm tra lại trước dispatch.
  Không tự bổ sung thiết bị mẫu khi model thiếu slot.
- Tách ngày được hỏi khỏi ngày hiện tại. “Ngày mai thứ mấy” trả ngày mai; ngày
  không hợp lệ được báo lỗi. Giờ và lịch dùng `MIRROR_TIMEZONE`, mặc định
  `Asia/Ho_Chi_Minh`; đã thêm cấu hình mẫu vào `.env.example`.
- Giữ ngữ cảnh action/địa điểm cho “ngày mai thì sao”, và ca sĩ cho “bài khác”.
  Kết quả của yêu cầu đã hủy không cập nhật ngữ cảnh. Giữ slot title/artist rỗng
  qua controller và service để yêu cầu theo ca sĩ không thành phát ngẫu nhiên.
- Giữ lời chào và truyện cười offline theo mẫu rõ ràng. Lệnh dừng dùng mẫu đầy
  đủ, tránh cắt lời nhầm câu “thời tiết…” khi trợ lý đang nói.

Chọn bài khác chính xác, loại bài đang phát và xếp hạng tên gần giống vẫn thuộc
BM-14; chưa đánh dấu BM-14 hoàn tất. Thay đổi slot ở trên chỉ giữ đúng ý định.
Smart Home vẫn là cập nhật widget theo BM-10, chưa có xác nhận thiết bị thật.

## 3. BM-05 — Lịch lặp, timezone và nguồn dữ liệu

File chính: [calendar_service.py](../../backend/services/calendar_service.py).

- Thay parser recurrence tự viết bằng `icalendar` và `recurring-ical-events`.
  Tái sử dụng đối tượng query, mở rộng lịch trong cửa sổ ngày cần hỏi.
- Xử lý INTERVAL theo tuần/tháng, COUNT, UNTIL, RDATE, EXDATE và các occurrence
  sửa/hủy bằng RECURRENCE-ID. Dữ liệu fixture có cả DST của America/New_York.
- Chuyển UTC/TZID sang timezone của gương. Giờ floating dùng timezone của feed
  hoặc mặc định của gương. Giữ thời điểm thực của occurrence, không dùng lại
  ngày gốc của series cho mọi lần lặp.
- DTEND là mốc kết thúc loại trừ: lịch cả ngày và lịch kết thúc lúc 00:00 không
  chiếm thêm ngày kế tiếp. Sự kiện qua đêm còn kéo dài được trả cho cả hai ngày.
- “Thứ sáu tuần sau” tính từ thứ hai của tuần sau; không trả thứ sáu tuần này.
- Widget lịch phân biệt lỗi lấy dữ liệu với lịch trống, đồng thời ghi rõ cache
  cũ trên tiêu đề; không còn hiện “không có lịch” khi chưa lấy được dữ liệu.
- Phân biệt `available`, `stale`, `unavailable`, `invalid_date`; payload có nguồn
  và `fetched_at`. Mất mạng có cache thì ghi rõ dữ liệu cũ; không có dữ liệu
  không được nói rằng người dùng không có lịch.
- Đưa cả khởi tạo singleton lịch và truy vấn vào worker khi gọi từ controller;
  khóa cập nhật cache/query để tránh hai truy vấn ghi đè trạng thái.

Cách dùng thư viện tham khảo [tài liệu recurring-ical-events](https://recurring-ical-events.readthedocs.io/en/v3.8.0/reference/api.html).
Đây chưa phải hoàn thiện toàn bộ I/O/deadline của BM-11 hoặc quản lý nguồn lịch
cá nhân tập trung của BM-21; URL lịch hiện có vẫn giữ nguyên.

## 4. BM-06 — Fallback Vision thực sự dùng backend

File chính: [photo_service.py](../../backend/services/photo_service.py),
[websocket_server.py](../../backend/transport/websocket_server.py).

- `TRIGGER_BACKEND_VISION` gọi thẳng nhánh OpenCV với `backend_fallback=True`,
  không gửi lại yêu cầu mở camera frontend dù client vẫn kết nối.
- Tối đa một lần fallback cho mỗi yêu cầu. Chụp có timeout 8 giây; phân tích
  Vision có timeout 20 giây. Lỗi trả `VISION_RESULT` trạng thái unavailable.
- Chụp frame không tạo ảnh người dùng trong gallery; phân tích qua file tạm
  riêng và dọn file sau khi xử lý. Vẫn nhận được lệnh ngắt khi chờ phân tích.

Timeout kết thúc việc chờ và loại kết quả muộn, không cưỡng bức dừng được SDK
hoặc driver đang chạy trong thread; deadline/thu hồi toàn diện vẫn thuộc BM-11/BM-19.

## 5. BM-07 — Phiên chụp và xác nhận lưu

File chính: [photo_session.py](../../backend/services/photo_session.py),
[photo_service.py](../../backend/services/photo_service.py),
[camera_service.py](../../backend/hardware/camera_service.py),
[CameraManager.js](../../frontend/modules/MMM-StateControl/js/camera/CameraManager.js),
[MMM-StateControl.js](../../frontend/modules/MMM-StateControl/MMM-StateControl.js).

Luồng trạng thái:

```text
opening → previewing → counting_down → capturing → saving → completed
                lỗi → failed       hủy/mất kết nối/hết hạn → cancelled
```

- Mỗi phiên có `photo_session_id`, trạng thái, client chịu trách nhiệm, task và
  tín hiệu hủy riêng. Một màn hình được chọn để mở camera và gửi ảnh; màn hình
  khác không kích hoạt chụp trùng. Backend kiểm tra cả mã phiên và client sở hữu.
- `photo_mode_active` được giữ trong countdown/capture/save, nên lệnh hủy vẫn
  có tác dụng. Phiên chụp độc lập với `request_id` của từng câu lệnh: wakeword
  hoặc lệnh “chụp” mới không làm mất xác nhận preview của cùng phiên.
- CameraManager chỉ trả thành công sau khi có video track đang sống, kích
  thước frame và playback. Giới hạn chờ quyền lấy stream/metadata; stream trả
  muộn sau hủy được đóng mà không tắt stream mới.
- Frontend gửi `PHOTO_PREVIEW_READY`, `PHOTO_CAPTURE_STARTED`, ảnh cùng mã phiên.
  Thiếu preview thì dùng camera backend khi chụp; không coi preview giả là thành công.
- Backend ghi file tạm riêng, rename sau khi ghi xong; tên ảnh dựa trên UUID của
  phiên. Chỉ gửi `PHOTO_CAPTURED` sau khi lưu thành công. Frontend chờ xác nhận
  này, không hiện “đã lưu/chụp thành công” ngay lúc gửi ảnh.
- Hủy trong lúc lưu đặt cờ chặn rename; thu hồi file của phiên chưa hoàn tất.
  Gói trùng, gói phiên cũ và gói từ client khác bị bỏ qua. Lỗi ghi đĩa gửi
  `PHOTO_FAILED`, không có thông báo thành công.
- Owner mất kết nối thì hủy phiên đang chạy; reconnect có snapshot mã/trạng
  thái phiên. Không tự tiếp tục một lần chụp đang dang dở trên client mới.
- Cleanup của phiên cũ chỉ dọn task của nó; không tắt chế độ mic hoặc xóa timer
  của preview mới nếu phiên khác đã bắt đầu trong lúc broadcast kết quả cũ.

Chưa hoàn thiện kiểm soát kích thước/loại ảnh và xác thực LAN của BM-15. Snapshot
ảnh ở đây phục vụ trạng thái/hủy; chưa có snapshot nghiệp vụ đầy đủ của BM-20.

## 6. BM-08 — Không trình bày mẫu như kết quả thật

- Thời tiết lỗi hoặc thiếu số liệu trả unavailable, không tạo nhiệt độ/độ ẩm
  mặc định. Ngày mai dùng dữ liệu dự báo ngày mai; thiếu ngày yêu cầu không
  quay về dữ liệu hôm nay. Dữ liệu hiện tại quá cũ có trạng thái stale và lời dẫn
  rõ ràng. Payload có source, fetched_at, observed_at và ngày được hỏi.
- Lời đáp thời tiết tạo từ các trường API đã kiểm tra; không gọi model để bổ
  sung số liệu hoặc đánh giá “dễ chịu” khi không có căn cứ.
- Vision không có provider, timeout, JSON sai hoặc phân tích lỗi trả danh sách
  rỗng/unavailable. Bỏ nhãn cố định và mọi phần trăm tin cậy do model sinh;
  frontend không tự tạo nhãn mẫu khi thiếu kết quả.
- Tìm ảnh thất bại trả None/unavailable; không trả ảnh Unsplash cố định không
  đúng chủ đề. Ảnh tải lỗi ở frontend bị bỏ và có thông báo, không đổi sang ảnh khác.
  Enrichment offline không tự tạo “facts” hay khẳng định đã cập nhật kiến thức.

BM-16 về HTML/TLS/quyền Electron vẫn chưa xử lý toàn bộ; việc dùng textContent
cho nhãn Vision mới không đồng nghĩa đã sửa mọi chỗ chèn HTML động.

## 7. BM-09 — Thực thi âm lượng và xác nhận

File mới: [volume_control.py](../../backend/hardware/volume_control.py).

- Phạm vi là **sink phát âm thanh mặc định của hệ thống tại máy chạy backend**,
  gồm TTS và nhạc Electron phát qua sink đó. Không thay âm lượng của client từ
  xa đang phát audio trên máy khác.
- Ưu tiên `wpctl`, dự phòng `pactl` nếu không có wpctl. Tăng/giảm dùng mức đang
  đọc cộng/trừ delta; mức tuyệt đối và kết quả được giới hạn trong 0–100%.
- Đặt âm lượng, bỏ mute và đọc lại để xác nhận. Không có mixer, lệnh lỗi,
  timeout, mức thực không khớp hoặc vẫn mute đều không được nói “đã thay đổi”.
- `VOLUME_RESULT` mang kết quả thực thi; sóng amplitude không còn được dùng để
  giả lập thay đổi âm lượng. Mỗi lệnh hệ thống có timeout 2 giây, không dùng shell.

Cú pháp wpctl đối chiếu [tài liệu chính thức](https://pipewire.pages.freedesktop.org/wireplumber/man/wpctl.html).
Máy chỉ dùng ALSA mà không có wpctl/pactl sẽ báo không hỗ trợ; chưa tự cài
mixer hay thay đổi âm lượng máy thật trong đợt này.

## 8. Kiểm thử và triển khai

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
node verification/frontend/test_voice_coordination.cjs
node verification/frontend/test_correctness.cjs
node --check frontend/modules/MMM-StateControl/MMM-StateControl.js
node --check frontend/modules/MMM-StateControl/js/core/SocketClient.js
node --check frontend/modules/MMM-StateControl/js/camera/CameraManager.js
node --check frontend/modules/MMM-StateControl/js/components/KnowledgeCard.js
node --check frontend/modules/MMM-StateControl/js/components/VisionPopup.js
node --check frontend/modules/MMM-StateControl/js/components/ScheduleWidget.js
git diff --check
```

| Bộ kiểm thử | Kết quả |
| --- | --- |
| Backend cấu trúc + điều phối nhóm 2 | 32/32 |
| Backend tính đúng đắn `test_correctness.py` | 36/36 |
| Frontend điều phối | 14/14 |
| Frontend tính đúng đắn | 13/13 |
| Cú pháp Python/JS, whitespace | Đạt |

Backend chạy ngoài sandbox đã được cho phép vì sandbox có lỗi đánh thức event
loop/thu gom executor đã ghi nhận ở nhóm 2. Lượt sandbox bị treo không tính pass.

Khi triển khai trên môi trường khác, cài dependencies lịch từ `requirements.txt`
vào đúng virtualenv, cập nhật **cả backend và frontend**, rồi khởi động lại.
Cấu hình `MIRROR_TIMEZONE` nếu khác mặc định. Cần thử thực tế: phủ định/mở khóa,
lịch cá nhân với cache mất mạng, từ chối quyền camera, hủy lúc countdown/save,
hai màn hình, rút kết nối, âm lượng tăng/giảm và mixer không sẵn sàng.

Các nhóm 4/5 chưa được triển khai: chưa sửa cache/Range nhạc, thuật toán xếp
hạng nhạc, deadline chung, xác thực LAN, toàn bộ HTML/TLS/Electron hay vòng đời
khởi động/shutdown. Bộ dependencies tái lập đầy đủ của BM-18 vẫn là việc riêng.

## Cập nhật nhóm 4

Các giới hạn BM-11/BM-13/BM-14 trong báo cáo này đã được xử lý tiếp ở
[báo cáo khép nhánh lỗi và nhạc](2026-11-18-error-paths-and-media-fixes.md).
Kết quả mới nhất là 108 backend + 37 frontend; các số phía trên là kết quả
của lượt sửa trước, không phải số kiểm thử toàn bộ hiện tại.
