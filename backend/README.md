# Backend Smart Mirror

Backend Python điều phối tương tác giữa micro, camera, loa, màn hình và các module MagicMirror². Chạy từ thư mục gốc bằng `python -m backend` hoặc `./run_backend.sh`. Cả hai đi vào `app_main.py`, nơi đọc cấu hình, khởi tạo thiết bị và chạy vòng lặp `asyncio`.

## Cấu trúc mã nguồn

| Thành phần | Trách nhiệm |
| --- | --- |
| [`mirror_server.py`](mirror_server.py) | Tạo `MirrorBackend` và ghép các nhóm chức năng dùng chung tài nguyên |
| [`controllers/`](controllers/) | Điều phối yêu cầu, trạng thái gương, vòng đời micro, thực thi tác vụ và dừng dịch vụ |
| [`voice/`](voice/) | Thu âm, dò từ khóa và khoảng im lặng, nhận dạng giọng nói (STT), tổng hợp và phát lời đáp (TTS) |
| [`ai/`](ai/) | Luật nhận diện ý định, xác thực tham số, định tuyến Groq/Gemini và phân tích ảnh bằng Gemini |
| [`services/`](services/) | Lịch, thời tiết, ảnh, cử chỉ, nhạc, Smart Home, đồng bộ Dashboard và bảo trì dữ liệu |
| [`transport/`](transport/) | WebSocket v1, chính sách truy cập, hàng đợi gửi theo client và HTTP cho ảnh, nhạc, diagnostics |
| [`hardware/`](hardware/) | Camera OpenCV, điều khiển nguồn màn hình và bộ trộn âm lượng |
| [`config.py`](config.py), [`paths.py`](paths.py) | Nạp cấu hình và xác định đường dẫn mô hình, dữ liệu, thư viện nhạc |
| [`models/`](models/) | Mô hình giọng nói và cử chỉ chạy cục bộ |

`MirrorBackend` là một đối tượng dùng chung trong tiến trình. Các mixin truy cập cùng trạng thái và thiết bị. `RuntimeState` giữ trạng thái phiên, `RequestSession` quản lý vòng đời yêu cầu và `SpeechSession` gắn lời đáp với lượt phát. `ActionDispatcherMixin` thực thi ý định sau khi các tham số đã qua kiểm tra. [Điều phối yêu cầu](controllers/request_session.py) · [Thực thi tác vụ](controllers/action_dispatcher.py)

## Luồng xử lý

### Giọng nói và hội thoại

1. Micro cung cấp PCM 16 kHz cho bộ dò openWakeWord. Sau “Hey Mirror”, backend chuyển sang lắng nghe, gửi biên độ âm thanh cho UI và dùng mức RMS để phát hiện cuối câu. Giới hạn thu lệnh mặc định là 15 giây. Backend ưu tiên nguồn PipeWire/PulseAudio khi cấu hình `MIC_PREFERRED_SOURCE` và có thể dùng PortAudio.
2. STT ở chế độ `auto` thử Groq khi có khóa, tiếp đến Google Web Speech rồi Zipformer cục bộ khi mô hình sẵn sàng. Chế độ `local` chuyển thẳng tới Zipformer. Chế độ `gemini` chọn Gemini cho bước STT.
3. Với văn bản nhận được, backend ưu tiên lệnh theo ngữ cảnh và luật cục bộ. Nếu cần, bộ định tuyến thử Groq rồi Gemini theo cấu hình. `intent_policy.py` xác thực action và tham số trước khi thực thi. Nhập lệnh trong terminal bắt đầu từ bước xử lý văn bản.
4. Backend gửi trạng thái và kết quả qua WebSocket. TTS dùng gTTS tiếng Việt và phát trên máy chạy backend. Có thể tổng hợp câu tiếp theo song song với việc phát câu hiện tại. Các câu cố định trong `CACHEABLE_PROMPTS` có thể dùng lại từ cache. Kể chuyện có luồng Gemini riêng, gửi từng phần cho UI và chia câu để đọc dần.

Wake word mới hoặc thao tác ngắt trên UI có thể hủy yêu cầu và lời đáp hiện tại. Deadline và worker có giới hạn bảo vệ vòng lặp chính khi tác vụ chậm. Watchdog thử mở lại micro khi thiết bị mất kết nối. [Điều phối hội thoại](controllers/conversation_controller.py) · [Vòng đời thiết bị](controllers/lifecycle.py) · [Luồng TTS](voice/tts_service.py)

### Camera, cử chỉ và chia sẻ ảnh

- Backend tạo `photo_session_id` và gắn phiên với client sở hữu. Client mở camera, gửi khung hình theo phiên và chụp khi đếm ngược kết thúc. OpenCV là đường dự phòng khi UI không lấy được ảnh.
- MediaPipe Palm Detection và Hand Landmark chạy qua ONNX trên CPU, đọc khung từ luồng xem trước của UI. Bộ dò theo dõi 21 điểm khớp để xác định bàn tay xòe. Mặc định, giữ tay ba giây ở giữa khung để bắt đầu đếm ngược hoặc ở rìa để hủy. Luồng theo dõi cần ba khung ổn định trước khi tính thời gian giữ.
- Backend kiểm tra JPEG và dung lượng đĩa, ghi tệp tạm rồi đổi tên thành `backend/data/screen_shot/photo_<session_id>.jpg`. `PHOTO_CAPTURED` được gửi sau khi lưu thành công. `PHOTO_FAILED` hoặc `CANCEL_PHOTO` kết thúc các nhánh lỗi, hủy và hết thời gian chờ.
- Chế độ `local` phục vụ ảnh qua URL ký theo từng tệp, mặc định có hiệu lực một giờ. Chế độ `r2` giữ ảnh gốc trên Pi và tải bản sao lên Cloudflare R2 bằng tác vụ nền. `PHOTO_SHARE_READY` cập nhật QR khi URL ký sẵn có kết quả. URL R2 hết hạn sau 15 phút. Việc dọn bản sao trên R2 do quy tắc vòng đời của bucket quản lý.
- Vision lấy một khung hình từ UI hoặc OpenCV, chuyển tới Gemini và gửi tóm tắt cho UI. Tìm ảnh web dùng đường xử lý riêng.

[Phiên chụp](services/photo_service.py) · [Xử lý cử chỉ](services/photo_gesture.py) · [Chia sẻ R2](services/photo_sharing.py) · [Quét QR trong mạng nội bộ](../README.md#quét-qr-trong-mạng-nội-bộ)

### Nhạc, màn hình và Smart Home

- **Nhạc.** Backend tìm trong thư viện [nhạc cục bộ](../frontend/modules/MMM-StateControl/music/), cache và nguồn trực tuyến. Bộ chọn xếp hạng tên bài, nghệ sĩ và phiên bản. Một tiến trình `mpv` do backend quản lý đọc tệp cục bộ trực tiếp hoặc đọc luồng qua proxy HTTP nội bộ. `ffprobe` xác minh tệp trước khi ghi nhận cache hoàn chỉnh. UI nhận `MEDIA_STATE` và khôi phục trạng thái từ snapshot khi kết nối lại. Nhạc tạm dừng khi tương tác giọng nói. `MUSIC_AUTO_RESUME_AFTER_VOICE=true` bật tự phát tiếp.
- **Màn hình và âm lượng.** Backend cập nhật trạng thái logic của gương và gọi bộ điều khiển màn hình theo môi trường Linux. Điều chỉnh âm lượng đọc lại giá trị từ bộ trộn để xác nhận kết quả.
- **Smart Home.** Chế độ mặc định là `simulated`. Chế độ `http` đọc danh sách thiết bị từ `SMART_HOME_CONFIG`. Adapter chỉ gửi trạng thái được khai báo và đọc lại bằng `GET` để xác nhận sau khi gửi `POST`.

[Dịch vụ nhạc](services/media_service.py) · [Trình phát mpv](services/music_player.py) · [Adapter Smart Home](services/smart_home.py)

### Lịch và Dashboard PC

Giờ và ngày dùng `MIRROR_TIMEZONE`. Khi dùng nguồn lịch trực tiếp, backend đọc iCalendar qua HTTPS và xử lý sự kiện lặp. Khi bật Dashboard, module [DashboardAgent](services/dashboard_agent.py) gọi `POST /api/v1/mirrors/exchange` kèm token thiết bị để gửi trạng thái và nhận lịch. Phía PC cần triển khai API tương ứng.

Theo cấu hình mẫu, heartbeat gửi khoảng mỗi giây khi kết nối ổn định. Pi đặt `calendar.check_updates=true` lúc khởi động, sau mỗi 60 giây kể từ lần kiểm tra lịch thành công hoặc khi nhận lệnh “Cập nhật lịch”. Lệnh này lấy bản lịch PC đang giữ. Việc làm mới nguồn iCalendar của PC chạy theo lịch riêng của máy chủ.

Máy chủ xử lý telemetry và phản hồi mỗi lượt. Khi `check_updates=false`, phản hồi có `calendar_bundle: null`. Khi cần kiểm tra, máy chủ so sánh `applied_revision` và `applied_sha256` để quyết định có gửi bản lịch mới. Tích hợp với Pi phiên bản trước có thể coi trường `check_updates` vắng mặt là `true`.

Pi kiểm tra bản lịch và lưu nguyên tử vào `backend/data/calendar/dashboard-v1.json`. Bản được áp dụng cấp dữ liệu cho câu hỏi lịch và sự kiện `CALENDAR_SYNC` trên UI theo cờ sử dụng của từng nguồn. Nếu đồng bộ lỗi, bản cũ vẫn được giữ. [Bản sao lịch](services/dashboard_calendar.py) · [Hợp đồng PC–Pi](../verification/reports/2026-11-21-dashboard-pc-pi-handoff.md)

## Giao thức và dữ liệu vận hành

- WebSocket v1 gửi snapshot khi kết nối, nhận lệnh từ client và trả ACK. `request_id`, `speech_id`, `photo_session_id` và `playback_id` gắn sự kiện với tác vụ tương ứng.
- WebSocket và HTTP mặc định lắng nghe trên loopback. Backend kiểm tra origin của giao diện, dùng token khi mở điều khiển qua LAN và ký URL riêng cho ảnh hoặc nhạc. Các điểm điều khiển, thư viện ảnh và `/health` áp dụng chính sách truy cập của backend.
- Cấu hình ưu tiên biến môi trường tiến trình, sau đó đến `backend/.env`. Nếu tệp này vắng mặt, backend dùng `.env` ở thư mục gốc. Mẫu liệt kê các nhóm cấu hình và giá trị mặc định.
- Tác vụ bảo trì dọn cache TTS và nhạc theo thời hạn, dung lượng và trạng thái sử dụng. Ảnh gốc được giữ mặc định. `/health` trả khả năng đã cấu hình, trạng thái và thống kê độ trễ p50/p95. Mốc khởi chạy TTS đo tới lúc tiến trình phát bắt đầu, trước khi có thể xác nhận âm thanh từ loa.

[Danh mục thông điệp](../docs/ActionFlows.md) · [Cấu hình mẫu](.env.example) · [Chính sách truy cập](transport/access.py)

## Kiểm tra và phát triển

Thư mục `verification/` ở gốc dự án tập trung bộ kiểm thử tự động trong `backend/` và `frontend/`, bài thử phần cứng và dữ liệu giọng nói trong `manual/`, công cụ đo trong `tools/` và kết quả trong `reports/`. [Hướng dẫn kiểm thử](../verification/README.md)

Chạy từ thư mục gốc với môi trường Python của dự án. Bộ kiểm thử backend cần thư viện trong `backend/requirements/requirements-core.txt`, quyền mở cổng loopback cho các ca HTTP/WebSocket và `ffmpeg` cho các ca xử lý media. Các ca hồi quy dùng thiết bị và API giả lập. Để thử thiết bị thật, sử dụng `verification/manual/` và `verification/tools/`.

```bash
.MMenv/bin/python -m pip check
.MMenv/bin/python -m backend.preflight
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
npm --prefix frontend run config:check
for suite in verification/frontend/*.cjs; do node "$suite" || exit 1; done
```

Preflight kiểm tra thư viện, tệp mô hình, công cụ hệ thống và cấu hình. Có thể kiểm tra trực tiếp camera và mô hình nhận tay bằng `.MMenv/bin/python verification/tools/test_palm_camera.py`, sau đó mở `http://127.0.0.1:8090` trên máy chạy công cụ. [Workflow kiểm thử](../.github/workflows/backend-offline.yaml) · [Cách chạy đồ án](../README.md#cài-đặt-và-sử-dụng)
