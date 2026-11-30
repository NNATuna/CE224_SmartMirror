# Nhóm 4 — Khép nhánh lỗi và luồng nhạc

Ngày thực hiện: **18/11/2026**.

## 1. Phạm vi và kết quả

Đã sửa local **BM-11, BM-13, BM-14** trên các thay đổi nhóm 2/3 hiện có.
Đã kiểm thử riêng từng mục trước khi chuyển mục: BM-11 đạt 10 ca đầu tiên,
BM-13 đạt 12 ca đầu tiên, BM-14 đạt 9 ca backend và 8 ca frontend đầu tiên.
Sau đó bổ sung các ca tích hợp và chạy lại hồi quy.

Kết quả cuối: **108/108 backend + 37/37 frontend đạt**, không có ca bị bỏ qua
trong môi trường này. API AI, micro, camera, màn hình và player được giả lập;
HTTP streaming thử bằng server loopback, audio WAV tự tạo. Có smoke test thật
với `ffprobe` trên fixture, không phát loa hoặc tải nhạc bên ngoài.

Chưa commit/push, chưa khởi động lại ứng dụng, chưa triển khai nhóm 5. Không
sửa `.env` hay xóa dữ liệu nhạc/cache/ảnh đang có.

## 2. BM-11 — Giới hạn thời gian và blocking I/O

File mới: [execution.py](../../backend/utils/execution.py).

- Có deadline theo context, ngân sách con không vượt thời gian còn lại của
  ngân sách cha. Worker nhận bản sao context, kiểm tra hủy/deadline trước và
  sau lời gọi; kết quả muộn không quay lại caller.
- Mỗi lane dịch vụ có tối đa **2 lời gọi blocking chưa kết thúc**, không có
  queue vô hạn. Khi đầy trả `ServiceBusy`; worker là daemon nên không giữ ứng
  dụng ở bước shutdown executor. Đây không phải cơ chế cưỡng bức dừng SDK.
- Watchdog yêu cầu dùng thời gian thực, không chờ coroutine cố tình bỏ qua
  cancellation. Quá hạn/hỏng dịch vụ trả `REQUEST_FAILED`, đưa UI về idle,
  dừng TTS và thu hồi phiên ảnh đang mở khi yêu cầu đó thất bại.
- Tách SDK enrichment, tìm ảnh, lịch, thời tiết, yt-dlp, DPMS, camera, ghi ảnh
  và lệnh âm lượng khỏi event loop ở các đường được sửa. Khởi tạo singleton
  lịch vẫn nằm cùng worker với truy vấn như nhóm 3.
- DPMS tuần tự hóa và có giới hạn chung cho chuỗi Wayland/X11/legacy; bỏ các
  lần gọi `turn_on()` đồng bộ, trùng với `set_state()`, trong wakeword.
- NLU có ngân sách chung cho Groq → Gemini → fallback. Mỗi provider/model có
  timeout riêng, tối đa 2 model, SDK retry tối đa 1 attempt. Lỗi 400/401/403/404
  không tiếp tục thử model khác trong cùng provider khi có mã lỗi tương ứng.
- Circuit breaker ở NLU/enrichment/Vision và lời gọi cloud STT/TTS: 3 lần lỗi
  được quan sát thì tạm bỏ qua lane trong 30 giây, thành công xóa lỗi. Hủy của
  người dùng không bị tính là provider hỏng.
- STT có deadline chung cho cloud/local, chừa thời gian cho local fallback;
  latency trả về bao gồm thời gian chờ cloud. Google Speech có operation timeout,
  ffmpeg chuyển FLAC có timeout và thu gom process khi quá hạn.
- gTTS có connect/read timeout; tổng hợp và player đều có giới hạn chờ. TTS
  hết hạn phát sự kiện lỗi và mở lại mic theo phiên. Câu có cache vẫn dùng được
  khi provider đang cooldown, không phải đợi worker mạng.
- Stream truyện truyền deadline/context vào producer; không thử model mới và
  lặp lại đoạn đã phát nếu stream lỗi sau khi đã có chunk.
- Tác vụ ảnh/feedback nhạc giữ quyền sở hữu riêng. Phiên ảnh dùng deadline của
  nó; feedback nhạc không bị bỏ vì câu lệnh nói trước đó đã hết hạn.
- Gửi WebSocket có timeout mỗi client. Chưa thay toàn bộ broadcast tuần tự
  bằng giao thức queue/backpressure của BM-20.

Các cấu hình mẫu trong [.env.example](../../backend/.env.example):

| Biến | Mặc định | Phạm vi |
| --- | --- | --- |
| `REQUEST_TIMEOUT` | 45s | Xử lý lệnh/action và deadline truyền cho TTS của lệnh |
| `STORY_TIMEOUT` | 180s | Producer/consumer truyện và TTS kế thừa |
| `NLU_TIMEOUT` | 8s | Toàn chuỗi NLU cloud/fallback |
| `PROVIDER_TIMEOUT` | 4s | Mỗi provider NLU/enrichment |
| `STT_TIMEOUT` | 10s | Cloud STT và local fallback |
| `TTS_SENTENCE_TIMEOUT` | 8s | Tổng hợp từng câu |
| `TTS_SESSION_TIMEOUT` | 180s | Trần phiên TTS; còn bị chặn bởi deadline cha |
| `DISPLAY_TIMEOUT` | 5s | Chuỗi điều khiển DPMS |
| `CALENDAR_TIMEOUT`, `WEATHER_TIMEOUT`, `IMAGE_TIMEOUT` | 10s | Mỗi dịch vụ tương ứng |
| `VISION_TIMEOUT` | 15s | Phân tích Vision |
| `PHOTO_TIMEOUT`, `PHOTO_SAVE_TIMEOUT` | 60s / 6s | Phiên ảnh / lưu ảnh |
| `MEDIA_LOOKUP_TIMEOUT` | 12s | Trích xuất nguồn nhạc |
| `MUSIC_STREAM_TIMEOUT` | 600s | Chờ writer và truyền HTTP audio |
| `WS_SEND_TIMEOUT` | 1s | Gửi tới từng client |

STT và hội thoại là hai giai đoạn: ngân sách sau khi thu âm tối đa lần lượt là
10s + 45s cho lệnh thường hoặc 10s + 180s cho truyện, chưa tính cửa sổ VAD/nghe.
Gửi thông báo/cleanup có thêm giới hạn riêng; fanout WebSocket vẫn tuần tự nên
chi phí còn phụ thuộc số client. Không coi 45s là SLA đầu cuối của phần cứng.

## 3. BM-13 — Cache chỉ nhận audio hoàn chỉnh

File mới: [music_stream.py](../../backend/transport/music_stream.py),
[music_cache.py](../../backend/services/music_cache.py).

- Cache mới nằm tại `music/.stream_cache/`, khóa SHA-256 của **extractor + ID
  nội dung**, không lấy tiêu đề làm tên cache. Hai nội dung trùng tiêu đề có
  file khác nhau; nguồn URL có chữ ký không được lưu trong manifest.
- Các lượt tải **toàn bộ** cùng ID dùng chung khóa writer; request sau đợi
  request trước hoàn tất rồi đọc cache. Trích xuất đồng thời cùng query cũng
  dùng chung task. Range có thể lấy phần cần seek riêng, không tham gia ghi
  cache toàn bộ; không buộc seek phải chờ tải hết bài.
- File tạm duy nhất cho mỗi lượt ghi. Chỉ promote khi request không có Range,
  upstream 200, không có Content-Range, có Content-Length hợp lệ và nhận đủ byte.
  Nếu metadata có `filesize` chính xác thì đối chiếu thêm với Content-Length.
- Kiểm tra MIME/chữ ký audio, xác minh container và packet audio bằng `ffprobe`,
  kiểm tra duration dương rồi rename nguyên tử. Không có `ffprobe`/probe lỗi
  thì vẫn có thể stream nhưng **không lưu thành cache hoàn chỉnh**.
- Manifest ghi ID, metadata, kích thước và SHA-256. Cache hit kiểm tra độ dài
  và hash; tái sử dụng kết quả xác minh nếu mtime/size/hash không đổi.
- Range được kiểm tra status, Content-Range và chiều dài tương ứng. Range
  `bytes=0-…`, suffix/open-ended, upstream bỏ qua Range trả 200 và HEAD đều
  không được ghi thành cache hoàn chỉnh mới.
- Upstream 403/404/416/429 và lỗi kết nối có kết quả HTTP rõ ràng. Session và
  response upstream đóng theo context trên mọi nhánh. `release()` không còn
  bị await như coroutine.
- Body tải thiếu/lỗi đĩa/decoder không tạo manifest hoàn chỉnh; client ngắt
  hoặc timeout dọn `.part` đang ghi. Lỗi write/flush/close không được promote
  file, và vẫn đi qua cleanup. Cache hợp lệ đã tải/xác minh xong có thể được giữ
  nếu client ngắt sau đó. Nếu đã gửi header thì đóng transport khi body hỏng,
  không cố gửi thêm một HTTP response thành công khác.
- Cache đã xác minh có thể phục vụ offline và Range trực tiếp, không phải
  tìm lại bài trên mạng. Không sửa/xóa thư viện hoặc cache cũ ngoài thư mục mới.

Không có quota/TTL/dọn rác định kỳ toàn kho trong đợt này; BM-22 vẫn mở. Khi
nguồn không công bố Content-Length, proxy chuyển tiếp nhưng không promote cache.

## 4. BM-14 — Chọn đúng nguồn và trạng thái thật của player

File mới: [music_catalog.py](../../backend/services/music_catalog.py).
File chính: [media_service.py](../../backend/services/media_service.py),
[MediaPlayerWidget.js](../../frontend/modules/MMM-StateControl/js/components/MediaPlayerWidget.js).

- So khớp riêng title/artist sau chuẩn hóa dấu/ký tự và nhãn kỹ thuật; bỏ luật
  khớp 50% token. Giữ các từ phân biệt bài và phiên bản như Remix, Acoustic.
  Tiêu đề gần giống không được coi là cùng bài; nhiều ca sĩ cùng tiêu đề có
  thể bị từ chối để người dùng nói rõ hơn.
- Metadata từ sidecar `.info.json`, tên file hoặc manifest nguồn đã xác minh.
  Giữ tên thực của nguồn được chọn, không gán tiêu đề theo yêu cầu. Tên file
  theo cả hai dạng `Artist - Title` và `Title - Artist` được xét theo slot.
- Thiếu metadata nghệ sĩ thì không tự nhận là đúng ca sĩ được hỏi. Điều này
  có thể làm giảm số bài tìm được offline trong kho cũ chỉ có tên bài; có thể
  bổ sung sidecar đúng hoặc nói rõ tên file/bài. Không đoán để phát nhầm.
- Yêu cầu chỉ ca sĩ giữ title rỗng. Các yêu cầu tiếp theo không có title cụ thể
  loại URL/tên/ID đang phát, tránh chọn lại cùng bài. Query online xét tối đa
  5 kết quả và vẫn phải khớp slot, không lấy mặc định kết quả đầu tiên.
- Không tìm thấy bản khớp trả state error và lời đáp rõ ràng, không tự phát
  sample hoặc đài nhạc cố định thay cho bài được yêu cầu.
- Gửi ID nguồn đã chọn cho proxy `/stream_music?id=…`; không tìm lại bằng
  query khác khi trình duyệt xin audio. Endpoint `?q=…` cũ còn tồn tại nhưng
  cũng chịu luật khớp chặt; truy vấn ghép mơ hồ có thể bị từ chối.
- URL proxy theo `MEDIA_PUBLIC_BASE_URL`, mặc định IP LAN/cổng HTTP của backend.
  Frontend có thể đặt `mediaHttpUrl` để ghi đè base public/reverse proxy. URL
  thư viện local vẫn theo origin MagicMirror, có mã hóa tên file Unicode/space.
- Mỗi lượt phát có `playback_id`. UI bắt đầu loading, chỉ chuyển “Đang phát”
  khi Audio phát `playing`; xử lý waiting/stalled, pause, ended, decode/network
  error và play promise bị từ chối. Không có source thì báo lỗi, không nạp sample.
- Audio instance, promise, callback và timer cũ không được đổi trạng thái bài
  mới. Resume sau giọng nói cũng chờ `playing`, giữ vị trí hiện tại, tuân theo
  `autoResumeMusicAfterVoice` và không tạo interval fade bị sót.
- Widget gửi `MEDIA_PLAYBACK` với ID về backend. Backend lưu trạng thái từng
  client, không dùng callback cũ cho selection mới. Client mất kết nối thì
  dữ liệu quan sát của nó không còn được coi là đang xác nhận phát; nếu không
  còn client có phản hồi, trạng thái tổng là unknown. Lệnh pause/stop lưu ý định
  riêng, chờ player phản hồi cho trạng thái thực tế.
- Bỏ câu TTS “đang phát…” trước xác nhận audio. Lượt mở nhạc mới dùng lời dẫn
  trung tính và không tự phát TTS làm nhạc vừa mở bị pause vĩnh viễn khi config
  auto resume đang tắt. Lỗi chọn bài vẫn có lời đáp của trợ lý.

So khớp bảo thủ có thể bỏ qua bản có metadata thiếu/khác tên, hoặc bản cover/live
không khớp slot. Chưa xác minh chất lượng kết quả tìm kiếm thật trên YouTube,
chưa tích hợp chuẩn tags cho mọi file cũ và chưa có snapshot media đầy đủ BM-20.
ID playback/content phục vụ điều phối, **không phải xác thực truy cập BM-15**.

## 5. Kiểm thử và dependencies

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
node verification/frontend/test_voice_coordination.cjs
node verification/frontend/test_correctness.cjs
node verification/frontend/test_media_player.cjs
git diff --check
```

| Bộ kiểm thử | Kết quả |
| --- | --- |
| Backend nhóm 2/3 trước đó | 68/68 |
| `test_io_deadlines.py` | 13/13 |
| `test_music_stream.py` | 17/17 |
| `test_music_selection.py` | 10/10 |
| Frontend voice / correctness / player | 15/15 + 13/13 + 9/9 |
| Cú pháp Python/JS, whitespace | Đạt |

Các ca HTTP dùng `aiohttp` server/client bind loopback: tải đồng thời, Range
0/middle/open/suffix, upstream lỗi, CDN bỏ qua Range, body thiếu, HEAD, client
ngắt, timeout giữa body, hash sai, trùng title, lỗi đĩa/probe và cache offline.
Kiểm thử frontend dùng Audio/DOM giả lập, không phải kiểm thử Electron thực tế.
Backend chạy ngoài sandbox đã được cho phép vì giới hạn asyncio/executor đã
được ghi ở các đợt trước.

Đã đối chiếu API timeout với thư viện đang cài và khai báo dependency trực tiếp
cần thiết. Không cài/nâng package trong đợt này:

| Dependency | Phiên bản môi trường đã thử | Thay đổi manifest liên quan |
| --- | --- | --- |
| Python | 3.13.5 | Backend mới cần Python 3.11+ cho asyncio.timeout |
| google-genai | 2.31.0 | `>=2.31.0,<3` để dùng HttpOptions/retry theo từng lời gọi |
| aiohttp | 3.14.5 | `>=3.9,<4` trực tiếp cho proxy/test HTTP |
| gTTS | 2.5.4 | `>=2.5.4,<3` trực tiếp cho timeout tổng hợp |
| SpeechRecognition | 3.17.0 | Giữ manifest hiện có |
| yt-dlp | 2026.8.19 | Giữ manifest hiện có |
| ffprobe | Có trên máy kiểm thử | Công cụ hệ thống tùy chọn; thiếu thì không promote cache |

Đây chưa phải lockfile/môi trường cài đặt tái lập đầy đủ BM-18. Cần cập nhật
backend/frontend cùng nhau và khởi động lại khi triển khai. Trên màn hình từ
xa/reverse proxy, cấu hình base HTTP công khai đúng dịch vụ `/stream_music`.

## 6. Giới hạn còn lại

SDK/driver đồng bộ đang chạy không thể bị Python thread cưỡng bức dừng an toàn.
Timeout giới hạn thời gian caller chờ và loại kết quả muộn; tối đa 2 call treo
cho mỗi lane, không tạo thêm vô hạn. Thao tác phần cứng đã xảy ra không được
rollback tự động. Shutdown/hotplug toàn hệ thống vẫn thuộc BM-19.

Chưa thử micro/camera/màn hình/loa thật, API cloud/CDN thật hoặc đo CPU/RAM/p95
trên Pi. Nhóm 5 về xác thực LAN, HTML/TLS/quyền Electron, cùng quota cache,
snapshot/reconnect media và CI tổng thể vẫn chưa triển khai.
