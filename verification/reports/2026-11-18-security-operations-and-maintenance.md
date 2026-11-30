# Nhóm 5–7: kiểm soát truy cập, vận hành và bảo trì

Ngày: **18/11/2026**. Thay đổi local, tiếp nối các nhóm 1–4; giữ các bản sửa và
kiểm thử trước đó. Không commit/push, khởi động ứng dụng thật hoặc cài/bật service.

## Kết quả và phạm vi

| ID | Thay đổi đã triển khai | Kiểm chứng và phần còn lại |
| --- | --- | --- |
| BM-15 | WS/HTTP mặc định loopback; điều khiển LAN cần token ≥32 ký tự, Origin allowlist; giới hạn cả kết nối đang AUTH, kích thước/rate/queue; ảnh có chữ ký theo file và thời hạn; gallery có quyền riêng; kiểm tra ảnh thật sau base64, bytes/pixel/format | HTTP/WS loopback integration và ảnh lỗi đạt; chưa thử phân vùng mạng triển khai thực |
| BM-16 | Dữ liệu động dùng textContent trong facts/lịch/Smart Home; Electron chỉ cấp camera đúng origin và từ đúng webContents, chặn audio/quyền khác, cửa sổ ngoài và navigation ngoài origin; bắt buộc contextIsolation/nodeIntegration=false/webSecurity/sandbox; lỗi chứng chỉ bị từ chối; tìm ảnh dùng TLS mặc định | Test markup, policy origin/quyền và TLS context; chưa chạy Electron/camera thật |
| BM-10 | Mặc định mô phỏng, widget và giọng nói ghi rõ; HTTP adapter nhận registry cấu hình riêng, POST rồi GET readback; chưa xác nhận thì không nói đã điều khiển thành công | Test confirmed/mismatch/timeout/unknown device; chưa gọi thiết bị IoT thật |
| BM-12 | Callback mic chỉ copy vào queue 16 block; worker lọc/wakeword/RMS VAD; đếm drop/overflow, bỏ backlog quá 0,5s; dùng timeout_sec, câu tối đa mặc định 15s; bỏ guard 0,65s và tránh reset phần đầu câu sau wakeword, không lặp frame mở đầu trong preroll | Test queue/timeout/buffer; chiến lược ngắt lời là wakeword. Chưa đo giọng nhỏ/ồn/vọng/hụt câu trên micro thật; chưa có AEC hay Silero VAD trong luồng này |
| BM-18 | Tách core/hardware; bổ sung requests/scipy/Pillow/qrcode/tzdata trực tiếp; constraints toàn bộ dependency closure đang dùng, preflight offline | Cài sạch core bằng constraints trên Python 3.13/Linux aarch64, pip check và cùng bộ test đạt; chưa cài sạch trọn hardware/model trên thiết bị đích |
| BM-19 | Bỏ fuser kill cổng; console add_reader có cleanup; watchdog mic/backoff 1–30s; shutdown request/photo/listen/background, mic/TTS workers/player, camera/client SDK/display/network; SIGTERM giữa startup hủy startup; HTTP lỗi đóng WS đã mở; có user service mẫu | Test SIGTERM/startup lỗi/console cancel/hotplug giả lập/shutdown lặp; bash syntax đạt. Chưa thử cắm/rút USB, boot hoặc systemd thật |
| BM-20 | Schema v1, version/seq/message_id; ACK handled, chống trùng message_id theo cửa sổ 128 trong mỗi kết nối; snapshot state/speech/photo/media/Smart Home/job và nội dung truyện tối đa 32.768 ký tự; queue điều khiển 64, amplitude gộp; client chậm timeout/reconnect | WS integration, slow client, schema/ACK/dedup và restore story/media đạt. ACK handled nghĩa handler đã xử lý, không thay thế PHOTO_CAPTURED, readback thiết bị hay MEDIA_PLAYBACK |
| BM-21 | Một nguồn `.env` gốc, ưu tiên environment; validate cấu hình truy cập/timezone/cache; bỏ URL lịch cá nhân; cache lịch tách theo hash feed; ngày/giờ và countdown dùng timezone gương; hết bảng ngày lễ âm báo unavailable; model path cấu hình được | Fixtures timezone/ngày/địa điểm trước đó cùng test không cấu hình feed và ngoài năm hỗ trợ đạt. Bảng ngày lễ âm 2025–2030 còn cần đối chiếu nguồn khi mở rộng |
| BM-22 | QR backend cục bộ; TTL/quota/temp cleanup; cache nhạc evict audio + manifest cùng nhóm và bảo vệ file đang tải; TTS không prune khi đang nói; ảnh cá nhân giữ mặc định, retention chỉ khi bật; từ chối lưu nếu thiếu dung lượng trống; nguồn stream có thời hạn | Test quota/TTL/protected/pair/temp, tổng hợp cùng câu đồng thời, QR PNG và low disk đạt. Chưa thử điện thoại trong LAN mất Internet |
| BM-23 | Trace tối đa 256 request: wakeword/endpoint/STT/NLU/action/player-start/TTS terminal/UI feedback/result; p50/p95; I/O lane calls/errors/p50/p95, CPU time/RSS peak; `/health` yêu cầu quyền; startup phân biệt configured và probed | Test bounded metrics/error không giữ payload, timeline và capabilities. Player-start chưa phải âm thanh tới loa; rAF ACK chưa phải đo màn hình vật lý. Chưa có latency/fallback/CPU/nhiệt thực nghiệm trên Pi |
| BM-24 | Bổ sung kiểm thử offline/fault/concurrency/HTTP/WS/frontend, workflow CI; cập nhật README/hướng dẫn/tiến trình và runbook phần cứng | 153 backend + 46 frontend đạt local; cùng 153 backend đạt trong venv core sạch. Workflow chưa chạy trên GitHub; chưa có biên bản E2E phần cứng |
| BM-25 | Canvas dừng ở idle/ẩn trang, 30fps cấu hình được; performanceMode bỏ blur/shadow, hỗ trợ reduced motion; harness đo frame p50/p95/long tasks/heap | Test throttle/visibility/stop đạt; **chưa nghiệm thu hiệu năng Pi trước/sau**. Giữ chính sách GPU hiện có chờ phép đo |
| BM-26 | ActionDispatcher tách khỏi routing/story; RuntimeState sở hữu trạng thái qua property facade; adapter thiết bị theo interface; HTTP template/proxy riêng; resources có thể inject để không khởi tạo thiết bị | Test injection/state owner và toàn bộ hồi quy đạt. Facade vẫn ghép mixin, không chuyển sang microservices hoặc viết lại toàn bộ router |

## Cấu hình và thay đổi cần chú ý khi chạy

Chi tiết đầy đủ tại [README backend](../../backend/README.md) và
[.env.example](../../backend/.env.example). Cập nhật backend và frontend cùng nhau.

- Mặc định HTTP/WS loopback. Muốn điện thoại nhận ảnh: bật `PHOTO_HTTP_HOST`,
  đặt `PHOTO_PUBLIC_BASE_URL`. Mở WS LAN cần `BACKEND_TOKEN` + `backendToken`
  frontend và origin UI chính xác. HTTP gallery/health cần Bearer token khi đã cấu hình.
- Link QR/ảnh mặc định 1 giờ, chỉ một ảnh; key tạm đổi khi restart. Audio có scope
  media, không đưa token điều khiển vào URL. QR không gửi link sang bên thứ ba.
- `CALENDAR_ICAL_URL` phải là feed HTTPS của bạn; thiếu cấu hình báo unavailable.
  Cache cũ trong source không được tự chọn thay cho feed chưa cấu hình.
- Smart Home mặc định mô phỏng. Registry HTTP chỉ hỗ trợ contract được mô tả
  trong runbook, chưa phải tích hợp sẵn Home Assistant/MQTT/vendor bất kỳ.
- TTS mặc định 7 ngày/128 MiB; nhạc sinh tự động 30 ngày/512 MiB; maintenance
  mỗi 5 phút, temp quá 1 giờ được dọn. Cache được bảo vệ có thể tạm vượt quota.
  Thư viện nhạc người dùng được giữ. `PHOTO_RETENTION_DAYS=0` giữ ảnh cá nhân;
  đặt >0 cho phép xóa ảnh quá hạn. Dung lượng trống tối thiểu để lưu ảnh: 128 MiB.
- `performanceMode`, `waveMaxFps` là tùy chọn frontend. Chưa tự thay mặc định GPU
  vì chưa có dữ liệu đo phù hợp với cấu hình màn hình/thiết bị đích.

## Kiểm thử và bằng chứng local

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
for suite in verification/frontend/*.cjs; do node "$suite" || exit 1; done
.MMenv/bin/python -m backend.preflight
.MMenv/bin/python -m pip check
bash -n run_backend.sh
git diff --check
```

- Backend: **153 ca**, không skip; frontend: **46 ca** (13 correctness, 9 media,
  15 voice, 9 security/performance/reconnect), không skip.
- Cài core vào venv mới trong `/tmp` bằng `requirements-core.txt` +
  `constraints-backend-py313-linux-aarch64.txt`; cùng **153 ca** đạt khi không có
  OpenCV/sounddevice/SciPy/ONNX/sherpa trong venv. `pip check` đạt cả hai venv.
- Parse AST **64 file Python**, kiểm tra cú pháp JavaScript module/Electron/harness,
  Bash và diff whitespace đạt. Preflight xác minh module/tool/model file/config
  hiện có; không gọi API hoặc mở mic/camera.
- API, synth/player và thiết bị dùng mock; HTTP/WS integration chỉ mở loopback.
  Không gửi lệnh đến IoT hoặc sử dụng thông tin lịch cá nhân. Smoke ffprobe từ
  nhóm 4 tiếp tục nằm trong hồi quy, dùng WAV tổng hợp thay vì nhạc tải ngoài.
- Bộ kiểm thử cần chạy ngoài sandbox ở môi trường này vì asyncio self-pipe/executor
  có thể treo trong sandbox; không coi lượt bị hủy vì sandbox là kiểm thử đạt.

Các log local tương ứng: `/tmp/groups567-final-backend.log`,
`/tmp/groups567-final-core.log`, `/tmp/groups567-final-test_*.log`,
`/tmp/groups567-preflight-final.json`, `/tmp/groups567-clean-install.log`.
Log `/tmp` là bằng chứng phiên làm việc, không thay thế log CI được lưu trữ.

## Nghiệm thu thiết bị còn cần thực hiện

1. Boot/service, cổng bận và SIGTERM khi đang nghe/nói/chụp/stream; kiểm tra process,
   thiết bị và file tạm sau shutdown. Rút/cắm micro thật, xác nhận phục hồi và số drop.
2. Bộ bản ghi tiếng Việt sát wakeword, ngắn/dài/nhỏ/nhạc nền/vọng TTS; ghi tỷ lệ
   mất đầu câu, false wake và khung mất. Chưa nhận trực tiếp “dừng” trong TTS.
3. Thiết bị IoT cấu hình thật: readback thành công/sai/timeout; không xác nhận thay
   đổi chỉ từ HTTP POST hoặc câu trả lời do model sinh.
4. Electron thật: origin/UI, quyền camera/audio và chứng chỉ lỗi; điện thoại được
   cấp link xem đúng một ảnh khi WAN tắt; link hết hạn không mở gallery/ảnh khác.
5. Dùng [measure_renderer.js](../tools/measure_renderer.js) trên cùng Pi/màn hình,
   ít nhất 60s mỗi trạng thái, so sánh trước/sau, GPU bật/tắt và performanceMode;
   lưu FPS/frame p95/long tasks/CPU/RSS/nhiệt cùng số drop mic và độ trễ điều khiển.

SDK/native call đang chạy không bị cưỡng bức kết thúc bằng Python thread: tín hiệu hủy loại kết quả muộn và native timeout giới hạn thời gian chờ. Cần kiểm tra việc giải phóng thực tế trên thiết bị.

Các bước này chưa được ghi nhận là đạt. BM-25 và phần nghiệm thu phần cứng của
BM-12/BM-18/BM-19/BM-22/BM-23/BM-24 vẫn có giới hạn kiểm chứng như bảng trên.
