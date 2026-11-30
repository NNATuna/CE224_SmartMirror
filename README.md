# Smart Mirror

Smart Mirror là đồ án môn học về gương thông minh trên Raspberry Pi 5. Gương hiển thị lịch và thời tiết, nhận lệnh bằng tiếng Việt, phát nhạc, chụp ảnh và chia sẻ ảnh qua mã QR.

## Cấu trúc hệ thống

Dự án phát triển **backend Python** và hai **module giao diện** chạy trên MagicMirror². MagicMirror² là nền tảng nguồn mở được tích hợp để bố trí module, phục vụ giao diện qua Node.js và mở giao diện bằng Electron hoặc trình duyệt. Đồng hồ, thời tiết và lịch cơ bản dùng các module có sẵn của nền tảng. [Giấy phép MagicMirror²](frontend/LICENSE.md)

| Thành phần | Vai trò trong dự án |
| --- | --- |
| [`backend/`](backend/) | Thu và xử lý giọng nói, xác định ý định, chạy tác vụ, quản lý camera, âm thanh, màn hình và kết nối với dịch vụ ngoài |
| [`MMM-StateControl`](frontend/modules/MMM-StateControl/) | Nhận trạng thái trợ lý, hiển thị câu trả lời và widget, xử lý xem trước camera, chụp ảnh và các nút điều khiển trên gương |
| [`MMM-DashboardCalendar`](frontend/modules/MMM-DashboardCalendar/) | Hiển thị lịch từ bản sao trên Pi khi bật đồng bộ Dashboard |
| [`frontend/config/`](frontend/config/) | Chọn module, bố trí màn hình và địa chỉ kết nối backend |
| [`diagrams/`](diagrams/), [`docs/`](docs/) | Sơ đồ, yêu cầu dự án, luồng xử lý và báo cáo kiểm thử giọng nói |
| [`verification/`](verification/README.md) | Kiểm thử backend và frontend, bài thử phần cứng và dữ liệu mẫu, công cụ đo, báo cáo hệ thống |

Theo cấu hình mẫu, giao diện chạy trên cổng `8080`. `MMM-StateControl` trao đổi trạng thái và sự kiện với backend qua WebSocket trên cổng `8085`, rồi chuyển dữ liệu lịch đã đồng bộ cho `MMM-DashboardCalendar`. Backend phục vụ ảnh, QR, proxy âm thanh và thông tin kiểm tra dịch vụ qua HTTP trên cổng `8086`.

- [Sơ đồ hệ thống](diagrams/smart-mirror-system.svg)
- [Sơ đồ tuần tự](diagrams/smart-mirror-sequence.svg)

## Các tính năng hoạt động thế nào?

| Tính năng | Luồng xử lý |
| --- | --- |
| **Trợ lý giọng nói** | Pi nhận biết “Hey Mirror” tại chỗ, thu câu lệnh đến khi người dùng ngừng nói rồi chuyển âm thanh thành văn bản. Backend ưu tiên luật tiếng Việt cho câu lệnh phổ biến, dùng AI trực tuyến khi cần và đã cấu hình. Kết quả hiện trên gương và có thể được đọc qua loa. |
| **Giờ, thời tiết và lịch** | Backend tính giờ, ngày và đếm ngày đến ngày lễ tại chỗ, lấy dự báo từ Open-Meteo và đọc lịch từ nguồn iCalendar hoặc bản đã đồng bộ. Widget lịch Dashboard và tính năng hỏi lịch dùng chung bản sao trên Pi. |
| **Chụp ảnh và tải qua QR** | Gương mở xem trước camera. Người dùng ra lệnh hoặc giơ bàn tay xòe ở giữa khung hình để chụp, giữ tay ở rìa để hủy. Backend xử lý cử chỉ tại chỗ, lưu JPEG rồi tạo QR dẫn tới ảnh trên Pi hoặc liên kết tải tạm từ Cloudflare R2 nếu bật. |
| **Nhận diện và tìm ảnh** | Với câu hỏi như “Đây là cái gì?”, giao diện gửi một khung hình từ camera để backend phân tích qua Gemini. Tìm ảnh theo từ khóa là một tác vụ riêng, dùng nguồn ảnh trên web. |
| **Phát nhạc và điều khiển thiết bị** | Backend ưu tiên thư viện nhạc cục bộ và bản đã lưu đệm trước khi tìm nguồn trực tuyến. `mpv` phát nhạc qua loa của Pi, còn giao diện hiển thị trạng thái. Backend cũng chỉnh âm lượng, điều khiển chế độ ngủ của màn hình và gửi lệnh Smart Home tới bộ mô phỏng hoặc thiết bị HTTP đã cấu hình. |
| **Đồng bộ Dashboard PC** | Pi chủ động gửi số liệu hệ thống và nhận bản lịch mới từ API trên PC. Khi mất kết nối, Pi vẫn đọc bản lịch đã lưu. Kho mã này chứa phần tích hợp trên Pi. Ứng dụng web và API Dashboard chạy riêng. |

[Danh mục lệnh và luồng xử lý](docs/ActionFlows.md) · [Kiến trúc chi tiết backend](backend/README.md) · [Tích hợp Dashboard](verification/reports/2026-11-26-chup-anh-qr-dashboard-server.md)

## Phần cứng

| Thiết bị | Vai trò |
| --- | --- |
| Raspberry Pi 5 | Chạy giao diện, backend và các mô hình nhận từ khóa, giọng nói cục bộ và cử chỉ. Bản thử nghiệm dùng Pi 5 với RAM 8 GB. |
| Màn hình gương | Hiển thị widget, phản hồi trợ lý, khung xem trước và ảnh. |
| Micro | Thu từ khóa đánh thức và câu lệnh. Thiết lập trên Pi có thể ưu tiên micro GoCheck qua đầu thu USB. |
| Webcam USB | Xem trước, nhận cử chỉ, chụp ảnh và lấy khung hình để phân tích. |
| Loa | Phát phản hồi bằng giọng nói và nhạc. Loa Bluetooth Tronsmart T7 là một cấu hình tham chiếu. |

[Kết quả thử webcam trên Pi](verification/reports/2026-11-21-webcam-fullhd.md) · [Các bước thử micro, loa và camera](verification/README.md#thử-trên-raspberry-pi)

## Cài đặt và sử dụng

Các lệnh chạy từ thư mục gốc trên Linux. Cần Python 3.11 trở lên, npm và Node.js trong dải `>=22.21.1 <23` hoặc `>=24`. Cài PortAudio để dùng micro và `mpv`, `ffmpeg`, `ffprobe` cho các tác vụ âm thanh.

### 1. Cài thư viện và cấu hình

Trên bản cài mới:

```bash
python3 -m venv .MMenv
.MMenv/bin/python -m pip install -r backend/requirements/requirements.txt
npm --prefix frontend ci

cp backend/.env.example backend/.env
cp frontend/config/config.js.sample frontend/config/config.js
```

Trong `backend/.env`, dùng `STT_PROVIDER=local` nếu muốn nhận dạng giọng nói trên Pi, hoặc giữ `auto` để dùng dịch vụ nhận dạng trực tuyến với mô hình cục bộ dự phòng. Điền `GROQ_API_KEY` hoặc `GEMINI_API_KEY` cho các tính năng tương ứng. Thời tiết, nhạc trực tuyến, Gemini và tổng hợp giọng nói chưa có trong cache cần Internet.

Trong `frontend/config/config.js`, chỉnh bố trí và vị trí thời tiết nếu cần. Cấu hình mẫu kết nối WebSocket qua `ws://localhost:8085`. Có thể dùng `frontend/.env` để ghi đè cổng giao diện hoặc tùy chọn Electron. [Mẫu backend](backend/.env.example) · [Mẫu giao diện](frontend/config/config.js.sample) · [Mẫu biến môi trường giao diện](frontend/.env.example)

### 2. Chạy và thử

Mở hai terminal:

```bash
# Terminal 1
./run_backend.sh --no-live-bar

# Terminal 2, Electron trên Wayland
npm --prefix frontend start
```

Trên X11, dùng `npm --prefix frontend run start:x11`. Để mở bằng trình duyệt, chạy `npm --prefix frontend run server` rồi truy cập `http://localhost:8080` trên cùng máy.

Nói “Hey Mirror” rồi thử “Mấy giờ rồi?”. Có thể gõ trực tiếp câu lệnh trong terminal backend để thử luồng xử lý trước khi kiểm tra micro. Để thử chụp, nói “Mở camera”, sau đó nói “Chụp ảnh” hoặc giữ bàn tay xòe ở giữa khung.

### Quét QR trong mạng nội bộ

Để trình diễn tải ảnh qua QR, đặt `PHOTO_SHARE_MODE=local`, `PHOTO_HTTP_HOST=0.0.0.0` và `PHOTO_PUBLIC_BASE_URL=http://<IP-của-Pi>:8086` trong `backend/.env`. Thay `<IP-của-Pi>` bằng địa chỉ của Pi trong mạng nội bộ, rồi khởi động lại backend. Điện thoại cần truy cập được địa chỉ này để mở ảnh. [Cấu hình mẫu](backend/.env.example)

## Kiểm thử và kết quả

Sau khi cài đặt, có thể kiểm tra môi trường backend và cấu hình giao diện từ thư mục gốc:

```bash
.MMenv/bin/python -m backend.preflight
npm --prefix frontend run config:check
```

Để chạy bộ hồi quy, thử micro, loa và camera riêng lẻ hoặc đo hiệu năng trên Pi, xem [hướng dẫn kiểm thử](verification/README.md).

- [Kiểm thử chụp ảnh, QR và đồng bộ Dashboard](verification/reports/2026-11-26-chup-anh-qr-dashboard-server.md)
- [Kết quả kiểm thử giọng nói tiếng Việt](docs/KetQuaKiemThuGiongNoi.md)

## Tài liệu kỹ thuật

- [Cấu trúc, giao thức và kiểm thử backend](backend/README.md)
- [Phạm vi và yêu cầu dự án](docs/BaoCaoPhamViVaYeuCau.md)
