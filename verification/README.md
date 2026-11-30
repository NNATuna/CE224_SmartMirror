# Kiểm thử và báo cáo Smart Mirror

Thư mục này chứa bộ kiểm thử cho luồng đang chạy trên gương, công cụ đo trên Raspberry Pi và báo cáo kết quả. Xem [README dự án](../README.md) để cài đặt hệ thống và [README backend](../backend/README.md) để tra kiến trúc và giao thức.

## Cấu trúc

| Thư mục | Nội dung |
| --- | --- |
| [`backend/`](backend/) | Kiểm thử Python cho xử lý câu lệnh, vòng đời yêu cầu và TTS, WebSocket/HTTP, lịch, camera, cử chỉ, QR và nhạc |
| [`frontend/`](frontend/) | Kiểm thử Node.js cho trạng thái giao diện, camera, widget lịch và nhạc, quyền camera Electron và kết nối lại |
| [`manual/`](manual/) | Chẩn đoán từng thiết bị hoặc từng tầng xử lý. [Mẫu giọng nói và danh sách câu lệnh](manual/data_voice_test/) |
| [`tools/`](tools/) | Xem luồng webcam có đánh dấu bàn tay, phân tích một ảnh, đo tốc độ suy luận và đo hiệu năng giao diện |
| [`reports/`](reports/) | Kết quả đo, điều kiện thử nghiệm, giới hạn và ghi chép kỹ thuật theo từng đợt |

## Chạy kiểm thử tự động

Chạy các lệnh từ thư mục gốc dự án với môi trường `.MMenv` đã tạo. Backend cần thư viện trong `backend/requirements/requirements-core.txt`, `ffmpeg` và `ffprobe` cho các ca media. Các ca tích hợp HTTP/WebSocket cần quyền mở cổng loopback. Kiểm tra cấu hình frontend cần các thư viện đã cài qua npm.

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
npm --prefix frontend run config:check
for suite in verification/frontend/*.cjs; do node "$suite" || exit 1; done
```

Để chạy riêng kiểm thử cử chỉ và widget nhạc:

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -p test_photo_gesture.py -v
node verification/frontend/test_media_player.cjs
```

Trạng thái phát nhạc lấy từ backend. Bộ kiểm thử kiểm tra việc backend điều khiển trình phát và giao diện hiển thị `MEDIA_STATE`. [Workflow CI](../.github/workflows/backend-offline.yaml)

## Thử trên Raspberry Pi

Để kiểm tra trọn luồng, khởi động backend và giao diện theo README dự án. Nói “Hey Mirror”, thử hỏi giờ rồi mở camera, chụp ảnh và quét QR. Lệnh nhập trực tiếp ở terminal backend hữu ích khi cần kiểm tra riêng phần điều phối mà không dùng micro. [Cách khởi động hệ thống](../README.md#2-chạy-và-thử)

Dùng các lệnh dưới đây khi cần kiểm tra riêng từng khâu. Các bài thử thiết bị cần môi trường đã cài thư viện phần cứng và quyền truy cập thiết bị.

| Mục đích | Lệnh chạy từ thư mục gốc |
| --- | --- |
| Thu âm 5 giây | `.MMenv/bin/python verification/manual/test_mic.py --seconds 5` |
| Nghe lại bản thu | `.MMenv/bin/python verification/manual/test_speaker.py --latest` |
| Kiểm tra wake word | `.MMenv/bin/python verification/manual/test_wakeup.py` |
| Nhận dạng bản thu bằng Zipformer | `.MMenv/bin/python verification/manual/test_stt.py --file verification/manual/records/latest.wav --provider local` |
| Kiểm tra phân loại câu lệnh | `.MMenv/bin/python verification/manual/test_llm.py --prompt "Mấy giờ rồi?"` |
| Kiểm tra webcam | `.MMenv/bin/python verification/manual/test_camera.py --snap` |
| Xem nhận cử chỉ trực tiếp | `.MMenv/bin/python verification/tools/test_palm_camera.py`, rồi mở `http://127.0.0.1:8090` |
| Phân tích cử chỉ trên một ảnh | `.MMenv/bin/python verification/tools/inspect_photo_gesture.py --image <đường-dẫn-ảnh>` |
| Đo suy luận trên ảnh mẫu | `.MMenv/bin/python verification/tools/benchmark_photo_gesture.py --iterations 300` |

Bản thu mới nhất nằm ở `verification/manual/records/latest.wav`. Để đo hiệu năng giao diện, chạy [measure_renderer.js](tools/measure_renderer.js) trong DevTools của MagicMirror.

## Báo cáo tham chiếu

- [Kết quả thử webcam trên Pi](reports/2026-11-21-webcam-fullhd.md)
- [Kết quả kiểm thử giọng nói tiếng Việt](../docs/KetQuaKiemThuGiongNoi.md)
- [Kiểm thử chụp ảnh, QR và đồng bộ Dashboard](reports/2026-11-26-chup-anh-qr-dashboard-server.md)
