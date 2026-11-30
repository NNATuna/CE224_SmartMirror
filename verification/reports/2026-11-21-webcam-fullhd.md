# Kiểm tra webcam Full HD trên Pi

Ngày: 21/11/2026. Thiết bị: USB Composite Device / USB Camera, `/dev/video0`.

## Kết quả phần cứng

- V4L2 liệt kê MJPEG 1920×1080 ở 30 hoặc 25 fps. YUYV chỉ có các chế độ thấp hơn.
- Yêu cầu MJPEG, 1920×1080, 30 fps: đọc được 10/10 frame có kích thước 1920×1080.
- Tổng thời gian đọc 10 frame gồm warmup khoảng 0,67 giây. Đây không phải benchmark
  FPS ổn định; 30 fps là cấu hình driver báo, chưa phải FPS đo dài hạn.
- Gọi trực tiếp `CameraService.capture_photo(save=False)` sau thay đổi: JPEG đầu ra
  1920×1080, 411.024 byte trong lần thử, Pillow giải mã và load thành công.
- Không lưu hoặc upload ảnh kiểm tra; dữ liệu chỉ nằm trong RAM.
- Driver/libjpeg báo `extraneous bytes before marker 0xd9` trên các frame MJPEG.
  Các frame vẫn giải mã được; JPEG đã encode lại được Pillow xác nhận đọc thành công.
  Chưa kết luận chất lượng quang học/focus hoặc khả năng Full HD nguyên bản của cảm biến.

## Thay đổi áp dụng

- Frontend yêu cầu Full HD cho cả preview chụp ảnh và quét camera, frame rate tối đa 30.
  Dùng `ideal` để camera/browser vẫn có thể chọn chế độ thấp hơn nếu cần.
- Backend dùng chung cấu hình MJPEG trước, sau đó 1920×1080/30 fps cho probe/chụp và
  fallback. Thiết lập định dạng trước kích thước tránh bị giới hạn bởi YUYV.
- JPEG ảnh chụp giữ quality 95 như lần cập nhật trước.
- Frame dẫn xuất cho nhận diện cử chỉ vẫn thu nhỏ tối đa 640px, không ảnh hưởng ảnh gốc.
- Kiểm thử frontend về chụp toàn frame và cử chỉ đều qua; chưa xác nhận kích thước stream
  thực tế bên Electron sau reload. Cần reload UI và restart backend để áp dụng đồng bộ.
