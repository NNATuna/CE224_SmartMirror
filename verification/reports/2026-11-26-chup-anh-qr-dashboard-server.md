# Báo cáo chức năng chụp ảnh, chia sẻ qua mã QR và Dashboard Server

**Dự án** Gương thông minh MagicMirror² trên Raspberry Pi 5

**Ngày lập** 26/11/2026

Gương cho phép người dùng chụp ảnh bằng giọng nói hoặc cử chỉ, xem lại ảnh trên màn hình và quét QR bằng điện thoại. Dashboard Server được thiết kế để giám sát gương từ xa và quản lý lịch cá nhân. Kho mã hiện có luồng chụp và chia sẻ ảnh, cùng phần tích hợp Dashboard phía Pi. Web/API chạy trên PC và đường truy cập HTTPS qua Cloudflare Tunnel thuộc phạm vi triển khai và nghiệm thu của máy chủ. [Tài liệu bàn giao PC–Pi](2026-11-21-dashboard-pc-pi-handoff.md)

## 1. Chụp ảnh và chia sẻ qua mã QR

### 1.1 Luồng chụp ảnh

1. **Mở xem trước.** Người dùng nói “Mở camera”. Backend tạo một phiên có mã `photo_session_id` và gửi `OPEN_PHOTO_PREVIEW` qua WebSocket. Một client MagicMirror giữ quyền điều khiển phiên. Khi trình duyệt mở camera thất bại hoặc cần chụp dự phòng, backend có thể lấy ảnh bằng OpenCV.
2. **Ra lệnh chụp hoặc hủy.** Khi đang xem trước, câu “Chụp ảnh” bắt đầu đếm ngược 3 giây. Nếu bật cử chỉ, mô hình MediaPipe chạy qua ONNX trên CPU kiểm tra bàn tay xòe và vị trí của tay trong khung xem trước. Theo cấu hình mẫu, giữ tay ở giữa trong 3 giây bắt đầu đếm ngược 5 giây, còn giữ ở vùng rìa trong 3 giây yêu cầu hủy. Người dùng cũng có thể nói “Hủy”. Phiên có thời gian chờ mặc định 60 giây.
3. **Lưu JPEG.** Frontend gửi ảnh theo mã phiên, hoặc backend lấy ảnh từ OpenCV. Backend kiểm tra dữ liệu JPEG và dung lượng ổ đĩa, ghi tệp tạm rồi chuyển thành `screen_shot/photo_<session_id>.jpg`. Mã phiên giúp bỏ qua gói gửi lặp hoặc kết quả thuộc phiên khác. Backend phát `PHOTO_CAPTURED` để hiện ảnh sau khi ghi thành công. Lỗi chụp hoặc lưu phát `PHOTO_FAILED`.
4. **Hiện QR.** Với chia sẻ cục bộ, giao diện lấy mã QR từ máy chủ HTTP trên Pi. Với R2, giao diện hiện ảnh đã lưu và trạng thái đang tải lên. Khi tác vụ nền kết thúc, `PHOTO_SHARE_READY` cập nhật QR hoặc báo lỗi chia sẻ theo đúng phiên.

[Dịch vụ chụp ảnh](../../backend/services/photo_service.py), [Nhận cử chỉ](../../backend/services/photo_gesture.py), [Camera trình duyệt](../../frontend/modules/MMM-StateControl/js/camera/CameraManager.js), [Cấu hình mẫu](../../backend/.env.example)

### 1.2 Hai chế độ chia sẻ ảnh

| Nội dung | Cục bộ (`PHOTO_SHARE_MODE=local`) | Cloudflare R2 (`PHOTO_SHARE_MODE=r2`) |
| --- | --- | --- |
| Đích của QR | Trang xem và tải đúng một ảnh tại `/view/{filename}` trên Pi. Pi tạo QR PNG qua `/qr/{filename}`. | URL GET ký sẵn để tải JPEG trực tiếp từ R2. Pi tạo QR PNG và gửi kèm kết quả qua WebSocket. |
| Điều kiện truy cập | Điện thoại phải truy cập được địa chỉ HTTP của Pi. Để chia sẻ trong LAN, cổng ảnh cần lắng nghe trên địa chỉ mà điện thoại truy cập được. Cấu hình mẫu chỉ lắng nghe trên loopback. | Pi cần Internet khi tải ảnh lên. Sau khi QR xuất hiện, điện thoại có thể dùng Wi-Fi hoặc 4G/5G để tải từ R2. |
| Kiểm soát truy cập | Chữ ký HMAC-SHA256 gắn với tên tệp và hạn dùng. Mặc định 3.600 giây. Quyền truy cập thư viện ảnh được kiểm tra riêng. | Kho lưu trữ riêng tư theo cấu hình triển khai. URL ký sẵn có hiệu lực 900 giây và có thể dùng nhiều lần trong khoảng đó. Giao diện ẩn QR khi hết hạn. |
| Xử lý lỗi | Điện thoại cần kết nối lại được với Pi để mở liên kết còn hạn. Ảnh gốc nằm trên Pi. | Tác vụ nền tải một ảnh mỗi lần và giữ tối đa một ảnh chờ. Khi lỗi hoặc hàng đợi đầy, giao diện báo chia sẻ thất bại và ảnh gốc vẫn nằm trên Pi. |

Mã QR chứa địa chỉ tải ảnh. Bản JPEG gốc và bản trên R2 có vòng đời riêng. Pi mặc định giữ ảnh gốc theo `PHOTO_RETENTION_DAYS=0`. Thời hạn 15 phút áp dụng cho URL ký sẵn. Việc xóa tệp trên R2 do quy tắc vòng đời của bucket quản lý, với cấu hình bàn giao dự kiến xóa các đối tượng có tiền tố `mirror-temporary/` sau một ngày. Luồng Pi → R2 hoạt động độc lập với Dashboard Server. [Máy chủ ảnh](../../backend/transport/http_server.py), [Chữ ký URL](../../backend/transport/access.py), [Tác vụ tải lên R2](../../backend/services/photo_sharing.py), [Giao diện xem ảnh](../../frontend/modules/MMM-StateControl/js/components/PhotoPreview.js), [Tài liệu bàn giao PC–Pi](2026-11-21-dashboard-pc-pi-handoff.md)

## 2. Dashboard Server

### 2.1 Kiến trúc và chức năng dự kiến trên PC

```mermaid
flowchart LR
    B["Điện thoại hoặc máy tính"]
    T["Cloudflare Tunnel"]
    PC["PC chạy Dashboard Web và API"]
    PI["Raspberry Pi 5 chạy MagicMirror và backend"]
    R2["Cloudflare R2"]

    B -->|"HTTPS và đăng nhập"| T
    PI -->|"HTTPS và Bearer token thiết bị"| T
    T --> PC
    PI -->|"Tải JPEG khi bật chia sẻ R2"| R2
    B -->|"Quét QR để tải từ R2"| R2
```

Thiết kế v1 phục vụ một người dùng và một gương. PC dự kiến chạy ứng dụng web/API, quản lý phiên đăng nhập, lưu dữ liệu lịch và phục vụ giao diện từ xa qua Cloudflare Tunnel. Pi chủ động kết nối tới PC để gửi số liệu và nhận lịch. Tunnel chuyển tiếp kết nối tới PC, nên luồng đồng bộ không yêu cầu mở cổng nhận kết nối trên Pi. [Kiến trúc và phạm vi Dashboard](2026-11-21-dashboard-pc-pi-handoff.md)

| Màn hình | Chức năng dự kiến |
| --- | --- |
| Tổng quan | Hiển thị trạng thái kết nối của gương, thời điểm cập nhật, tài nguyên hệ thống, lịch sắp tới và lỗi gần đây. |
| Mirror | Chi tiết CPU, RAM, swap, dung lượng đĩa, nhiệt độ, mạng, uptime, trạng thái trợ lý và số client WebSocket. Hiện dữ liệu chưa đo dạng “Chưa có dữ liệu”. Đánh dấu mất kết nối sau 60 giây không nhận heartbeat và giữ mẫu gần nhất kèm thời điểm nhận. |
| Lịch cá nhân | Quản lý nguồn iCalendar từ URL HTTPS hoặc tệp `.ics`. Đặt tên, màu và cờ sử dụng riêng cho hiển thị (`display`) và hỏi đáp (`query`). PC tải và kiểm tra dữ liệu trước khi phát hành sang Pi. |
| Nhà mô phỏng | Hiển thị sơ đồ phòng, trạng thái và thao tác thiết bị mô phỏng. Trạng thái được lưu phía PC. |

### 2.2 API trao đổi và đồng bộ lịch

Pi gọi `POST /api/v1/mirrors/exchange` với `Authorization: Bearer <token-thiết-bị>`. Request chứa phiên bản giao thức, `device_id`, mã phiên chạy backend, số thứ tự mẫu, thời điểm gửi, số liệu hệ thống, trạng thái gương và trạng thái đồng bộ lịch. Token của Pi dành riêng cho API thiết bị. Trình duyệt dùng cơ chế đăng nhập của Dashboard. Pi yêu cầu HTTPS theo mặc định, không theo chuyển hướng và giới hạn phản hồi ở 2 MiB. [Dashboard agent](../../backend/services/dashboard_agent.py), [Thu thập số liệu](../../backend/services/system_monitor.py), [Hợp đồng API v1](2026-11-21-dashboard-pc-pi-handoff.md#4-hợp-đồng-pcpi-v1-phải-triển-khai-khớp)

Theo cấu hình mặc định, Pi gửi heartbeat khoảng mỗi giây khi kết nối ổn định. Pi đặt `calendar.check_updates=true` lúc khởi động, mỗi 60 giây sau lần kiểm tra lịch thành công hoặc khi người dùng nói “Cập nhật lịch”. PC trả `calendar_bundle: null` nếu heartbeat chỉ gửi số liệu hoặc chưa có bản lịch thay đổi cần gửi. Nguồn iCalendar được làm mới theo tác vụ riêng phía PC. Lệnh thoại yêu cầu Pi lấy bản lịch PC đang giữ. [Dashboard agent](../../backend/services/dashboard_agent.py), [Tài liệu bàn giao PC–Pi](2026-11-21-dashboard-pc-pi-handoff.md)

Bản lịch gồm `revision` và tối đa 16 nguồn, mỗi nguồn chứa nội dung ICS cùng cờ sử dụng và trạng thái. Pi kiểm tra toàn bộ bản trước khi ghi vào `data/calendar/dashboard-v1.json` bằng cơ chế thay tệp nguyên tử. Ở lượt trao đổi tiếp theo, Pi gửi `applied_revision` và `applied_sha256` để xác nhận bản backend đã áp dụng. Pi từ chối bản có revision thấp hơn hoặc cùng revision nhưng khác nội dung. Khi mất kết nối, Pi tiếp tục dùng bản đã lưu và đánh dấu lịch cũ sau ngưỡng 60 giây. [Bản sao lịch trên Pi](../../backend/services/dashboard_calendar.py), [Kiểm thử hợp đồng và dữ liệu lịch](../backend/test_dashboard.py)

Backend gửi sự kiện nền `CALENDAR_SYNC` để MagicMirror cập nhật lịch thường trực. Module `MMM-DashboardCalendar` mặc định hiển thị tối đa tám mục trong bảy ngày tới từ các nguồn được bật hiển thị. Hỏi đáp bằng giọng nói đọc các nguồn được bật truy vấn trong cùng bản sao cục bộ. Dashboard bridge chỉ được kích hoạt khi có `DASHBOARD_SERVER_URL` và cấu hình thiết bị hợp lệ. [Module lịch MagicMirror](../../frontend/modules/MMM-DashboardCalendar/MMM-DashboardCalendar.js), [Dashboard agent](../../backend/services/dashboard_agent.py), [Cấu hình mẫu](../../backend/.env.example)

## 3. Kết quả kiểm thử và phạm vi nghiệm thu

| Hạng mục | Kết quả ghi nhận | Phạm vi |
| --- | --- | --- |
| Webcam USB trên Pi | 10/10 khung có kích thước 1920 × 1080 qua V4L2. Một ảnh JPEG 1920 × 1080 từ OpenCV được Pillow giải mã thành công. | Thử trực tiếp ngày 21/11/2026. Độ phân giải thực tế của luồng Electron phụ thuộc vào chế độ camera và trình duyệt chọn. [Báo cáo webcam](2026-11-21-webcam-fullhd.md) |
| Chụp và lưu ảnh theo lệnh | 5/5 lượt phát `PHOTO_CAPTURED` và lưu đúng byte của JPEG mẫu. P50/P95 từ đầu vào PCM đến sự kiện lưu xong là 3.056,0 / 3.064,2 ms, gồm 3 giây đếm ngược. | Đợt đo 25/11/2026 dùng ảnh mẫu qua bộ chụp mô phỏng. [Báo cáo kết quả](FinalResult.md) |
| R2 | Lần bàn giao ghi nhận đã tải ảnh thử lên R2, tải lại qua URL ký sẵn và tạo QR thành công. Đối tượng thử đã được xóa. | Việc xóa tự động theo quy tắc vòng đời là hạng mục kiểm tra riêng trên bucket. [Biên bản bàn giao](2026-11-21-dashboard-pc-pi-handoff.md#7-cấu-hình-pi-để-kết-nối-pc-sau-khi-pc-sẵn-sàng) |
| Dashboard phía Pi | Các ca tích hợp bao phủ xác nhận revision/hash ở lượt sau, lịch định kỳ và làm mới thủ công, phản hồi quá lớn, bản lịch lỗi và khôi phục cache sau khi khởi động lại. | Sử dụng máy chủ giả và dữ liệu kiểm thử. [Bộ kiểm thử Dashboard](../backend/test_dashboard.py) |
| Dashboard Server trên PC | Việc đăng nhập từ ngoài LAN, nhận heartbeat qua Tunnel và đồng bộ lịch PC–Pi cần được xác nhận trong đợt nghiệm thu hai máy. | Kho mã hiện tại cung cấp client phía Pi và hợp đồng API. [Tiêu chí nghiệm thu PC–Pi](2026-11-21-dashboard-pc-pi-handoff.md#9-nghiệm-thu-hai-phía) |

Trong lần kiểm tra ngày 26/11/2026, 31 ca backend về cử chỉ, bản sao lịch, lệnh làm mới, thu thập số liệu và tải ảnh R2 giả lập đều đạt. Hai tệp kiểm thử frontend về Dashboard và cử chỉ cũng đạt. Các ca tích hợp HTTP cần socket loopback dừng ở bước khởi tạo vì môi trường hiện tại chặn mở socket. [Kiểm thử backend](../backend/), [Kiểm thử frontend](../frontend/)

Các ca nghiệm thu trọng tâm gồm quét QR LAN để mở đúng ảnh, quét QR R2 bằng 4G/5G trước và sau khi liên kết hết hạn, và xác nhận ảnh gốc vẫn mở được khi tải lên thất bại. Với Dashboard, kiểm tra truy cập bằng trình duyệt đã đăng nhập từ ngoài LAN, trạng thái offline khi Pi ngừng gửi heartbeat, ACK sau khi đổi bản lịch và khả năng đọc lịch đã lưu khi PC mất kết nối.
