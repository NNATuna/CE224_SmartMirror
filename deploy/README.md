# Vận hành backend

Mẫu có thật trong repo: [smart-mirror-backend.service](systemd/smart-mirror-backend.service).
Chưa có script cài Pi/Bluetooth/xoay màn hình tự động hoặc unit kiosk trong thư mục này.

1. Cài Python 3.11+, Node theo `package.json`, PortAudio và các công cụ cần dùng:
   `ffmpeg`, `ffprobe`, `mpv`, `wpctl`/`pactl`; DPMS tùy X11/Wayland của thiết bị.
2. Tạo `.MMenv`, cài `requirements.txt`. Có thể dùng `requirements-core.txt`
   cho server không có thiết bị; `requirements-hardware.txt` thêm audio/camera/model runtime.
   Bộ constraints đã chạy kiểm thử là Python 3.13/Linux aarch64:
   `python -m pip install -r requirements.txt -c constraints-backend-py313-linux-aarch64.txt`.
   Nền tảng khác cần resolve và kiểm thử riêng. Model không được tải tự động.
3. Sao chép `.env.example` thành `.env`, cấu hình API/feed của bạn. Chạy
   `.MMenv/bin/python -m backend.preflight` và `.MMenv/bin/python -m pip check`.
   Preflight chỉ kiểm tra module/tool/file/config; chưa chứng minh thiết bị/model/API hoạt động.
4. Chạy `./run_backend.sh --no-live-bar`. Cổng đang dùng sẽ gây lỗi khởi động;
   runner không kill tiến trình khác.
5. Nếu dùng systemd **user service**, thay mọi `/ABSOLUTE/PATH/MagicMirror-master`
   trong mẫu bằng đường dẫn checkout. Sao chép mẫu vào `~/.config/systemd/user/`,
   rồi `systemctl --user daemon-reload` và `systemctl --user enable --now smart-mirror-backend`.
   Kiểm tra `journalctl --user -u smart-mirror-backend -f`. Việc cài/bật service chưa được thực hiện trong đợt sửa.

## Truy cập và chia sẻ ảnh

Mặc định WS/HTTP ở loopback. Chỉ origin `http://localhost:8080` và
`http://127.0.0.1:8080` được UI sử dụng; đổi cổng/HTTPS phải khai báo origin chính xác
trong `BACKEND_ALLOWED_ORIGINS`. CLI local không có Origin vẫn được phép khi chưa đặt token.

Muốn điện thoại tải ảnh qua LAN: đặt `PHOTO_HTTP_HOST=0.0.0.0`,
`PHOTO_PUBLIC_BASE_URL=http://<IP-gương>:8086`. Giữ `BACKEND_HOST=127.0.0.1` nếu
không cần điều khiển từ xa. Link ảnh/QR có chữ ký, chỉ cho một ảnh, mặc định hết hạn
sau 1 giờ. Gallery không cho truy cập LAN chỉ bằng link ảnh. Người có link xem được
ảnh trong thời hạn đó; đổi key hoặc khởi động lại khi dùng key tạm sẽ thu hồi link cũ.
QR được tạo trên backend bằng `qrcode`, không gửi link sang dịch vụ ngoài.

Mở điều khiển LAN cần `BACKEND_TOKEN` ngẫu nhiên ít nhất 32 ký tự, cùng
`config.backendToken` trong MMM-StateControl và origin UI trong allowlist.
Token đi qua frame AUTH đầu tiên (3 giây), không nằm trong URL. HTTP điều khiển,
gallery và `/health` dùng `Authorization: Bearer <token>`; audio dùng link có scope
media. Dùng HTTPS/WSS qua reverse proxy khi cần bảo vệ token và ảnh trên đường truyền.
Giới hạn: 8 kết nối (kể cả đang xác thực), 60 gói/10 giây/client, gói 6 MiB,
ảnh giải mã tối đa 4 MiB và 12 triệu pixel, queue điều khiển 64 gói/client.

## Smart Home và giọng nói

`SMART_HOME_MODE=simulated` là mặc định; widget/giọng nói ghi rõ mô phỏng.
Mode `http` yêu cầu `SMART_HOME_CONFIG` trỏ đến registry JSON do bạn cấu hình:

```json
{
  "Đèn phòng khách": {
    "url": "https://device.example/control",
    "allowed_states": ["ON", "OFF"],
    "token_env": "LIVING_ROOM_DEVICE_TOKEN"
  }
}
```

Adapter hỗ trợ contract `POST {"status":"ON"}`, sau đó `GET` trả
`{"status":"ON"}`. Chỉ tên và trạng thái trong registry được gửi; readback khác
hoặc timeout sẽ báo chưa xác nhận. Đây chưa phải tích hợp sẵn mọi nền tảng IoT.
Không đặt token trong registry hoặc commit file cấu hình thật.

VAD hiện là RMS. Callback chỉ đệm audio, worker thực hiện lọc/wakeword/VAD.
Queue 16 block; khung quá cũ bị bỏ và có bộ đếm. Block 1.280/16 kHz cho tối đa
12,5 lần cập nhật amplitude/giây. Barge-in bằng wakeword rồi nói lệnh; nhận trực tiếp
“dừng” khi TTS đang phát chưa được bật vì chưa có AEC/đánh giá vọng trên thiết bị.
Watchdog thử mở lại mic với backoff 1–30 giây. `MIC_MAX_SPEECH_SECONDS` mặc định 15;
`timeout_sec` được lưu và dùng, guard sau wakeword mặc định 0 để tránh mất đầu câu.

## Cache, chẩn đoán và đo Pi

Maintenance chạy mỗi 5 phút: TTS TTL 7 ngày/128 MiB, nhạc sinh tự động TTL 30 ngày/
512 MiB, dọn temp cũ 1 giờ. Cache đang dùng được bảo vệ; TTL/quota có thể tạm vượt
khi đang phát/tải. Không dọn thư viện nhạc người dùng. Ảnh cá nhân không tự xóa;
chỉ bật `PHOTO_RETENTION_DAYS>0` khi chấp nhận xóa ảnh quá hạn. Lưu ảnh từ chối khi
đĩa còn dưới `PHOTO_MIN_FREE_MB`, mặc định 128 MiB.

`GET /health` có capability và p50/p95 theo mốc request/wakeword, NLU, action,
khởi chạy player TTS, kết thúc TTS, ACK UI; giữ tối đa 256 trace, không lưu lời nói
trong metrics. Player được khởi chạy chưa chứng minh loa đã phát âm thanh, ACK UI
sau rAF chưa phải phép đo màn hình vật lý. `ai_configured` cũng chưa là API healthy.

Frontend dừng canvas khi idle/ẩn trang, giới hạn 30 fps. Đặt `performanceMode: true`
để bỏ blur/shadow, `waveMaxFps` để đổi giới hạn. GPU vẫn theo `ELECTRON_ENABLE_GPU`.
Trên Pi, dùng [measure_renderer.js](../scripts/measure_renderer.js) trong DevTools;
đo ít nhất 60 giây cho idle/listening/speaking/photo/music với cùng độ phân giải,
so sánh GPU bật/tắt và preset; lưu frame p50/p95, long tasks, CPU/RSS, nhiệt độ.
Chưa có số đo Pi hay đánh giá tiếng nói/thiết bị thật trong đợt sửa này.
