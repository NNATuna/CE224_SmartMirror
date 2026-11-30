# Báo cáo bàn giao: Dashboard cá nhân trên PC và hệ thống gương trên Pi

Ngày lập: 21/11/2026 — múi giờ sử dụng: `Asia/Ho_Chi_Minh`.

Tài liệu này dành cho phiên Codex tiếp theo trên PC server. Đây là đặc tả triển khai
và hợp đồng giao tiếp với phía Pi, không phải xác nhận đã triển khai hệ thống hai máy.
Phần cuối ghi rõ những gì đã có trên Pi và việc còn lại.

## 1. Quyết định và phạm vi đã thống nhất

- Một người dùng cá nhân; một gương. Không làm hệ thống đa người dùng/đa hộ gia đình.
- Dùng PC có Internet làm server, chưa thuê VPS. PC cần bật và không sleep khi sử dụng.
- Gương tiếp tục chạy MagicMirror²/Node và backend Python trên Pi 5.
- Dashboard mở từ điện thoại hoặc máy tính ở mạng bất kỳ bằng trình duyệt, có đăng
  nhập; thiết bị truy cập không cần cài Tailscale/VPN. Chọn hướng Cloudflare Tunnel
  trên PC để cung cấp URL HTTPS. Chưa triển khai tunnel hoặc mua dịch vụ.
- Chi phí, tên miền và gói dịch vụ chưa chốt; người dùng sẽ nghiên cứu sau. Không tự
  mua tên miền, đăng ký gói trả phí hoặc cấu hình tài khoản Cloudflare trong phiên kế tiếp
  nếu chưa được yêu cầu. Công việc xây dashboard và API có thể thực hiện cục bộ trước.
- Giao diện nhẹ, đẹp, responsive: HTML/CSS tùy chỉnh và JavaScript thuần. Không bắt
  buộc React, Vite, Tailwind hay framework giao diện khác.
- FastAPI/Python là hướng đề xuất cho backend PC. Không chuyển backend Pi sang FastAPI.
- Loại bỏ hoàn toàn phần năng lượng, công suất, kWh và chi phí điện khỏi sản phẩm.
- Ngôi nhà chỉ mô phỏng: chưa có ESP32/đèn/cảm biến thật, không gửi lệnh thiết bị thật.
- Không có thư viện ảnh, upload ảnh, QR hay chia sẻ ảnh trong dashboard. Luồng QR thuộc
  lúc chụp ảnh trên gương và đi trực tiếp từ Pi đến R2, độc lập PC.
- Không thêm điều khiển tắt/reboot máy, thực thi shell hoặc chỉnh khóa AI từ xa trong v1.

Nguồn tham khảo giao diện cũ là thư mục `~/Desktop/web` trên máy Pi hiện tại. Thư mục đó
không được sửa trong công việc này và có thể không tồn tại trên PC. Chỉ tham khảo cấu
trúc thao tác lịch/thiết bị; không mặc định giữ nguyên công nghệ hoặc endpoint cũ.

## 2. Các màn hình cần xây trên PC

### Tổng quan

Trạng thái kết nối gương, thời điểm cập nhật, CPU/RAM/nhiệt độ, dung lượng ổ đĩa,
lịch sắp tới, lỗi cần chú ý. Không hiển thị giá trị giả khi chưa có dữ liệu.

### Mirror

- CPU tổng hệ thống 0–100%, số CPU và load average.
- RAM tổng/khả dụng/đang dùng, tỷ lệ RAM; swap tổng/đang dùng.
- Dung lượng filesystem chứa repo, uptime Pi, nhiệt độ CPU nếu đọc được.
- Byte nhận/gửi tổng và tốc độ mạng gộp các interface ngoài loopback. Có thể gồm cả
  interface VPN; không coi đây là tốc độ riêng Internet hoặc riêng dashboard.
- RSS hiện tại của tiến trình backend; đây không phải tổng RAM Electron/Node/STT.
- State/sub-state của trợ lý, số client WebSocket, các capability, lỗi và độ trễ.
- Số client WebSocket không chứng minh màn hình vật lý đang sáng hoặc hình được render.
  `camera_constructed` chỉ cho biết đã tạo đối tượng camera; `ai_configured` không phải
  xác nhận API còn quota hoặc đã gọi thành công. Dùng nhãn đúng mức bằng chứng.
- Giá trị không đo được là `null`, hiển thị “Chưa có dữ liệu”; CPU/rate mạng mẫu đầu
  tiên là null vì cần hai mốc đo. Tuyệt đối không đổi null thành 0% hoặc “bình thường”.
- PC lấy thời điểm nhận heartbeat làm căn cứ online; quá 60 giây không nhận thì đánh
  dấu mất kết nối, giữ số liệu cuối và hiển thị thời điểm đo/nhận. Không gọi số cũ là live.

### Lịch cá nhân

- Thêm/sửa/xóa nguồn link iCal HTTPS hoặc upload `.ics`.
- Đặt tên, màu, enabled; lựa chọn độc lập nguồn dùng hiển thị (`display`) và hỏi đáp
  (`query`). Một người có thể có nhiều nguồn: học tập, cá nhân, ngày lễ.
- Xem hôm nay, 7/14/30 ngày, lọc theo nguồn; hiển thị trạng thái và lần tải nguồn cuối.
- Link có thể refresh; upload là snapshot và cần upload lại để thay đổi.
- Chưa có chỉnh từng sự kiện/ghi ngược Google Calendar. iCal là luồng đọc.
- Ngày lễ Việt Nam là một nguồn trong danh sách chung, không còn một nguồn độc lập
  không liên quan đến trợ lý. Khi khởi tạo cấu hình trên PC, đề xuất nguồn ngày lễ:
  `https://calendar.google.com/calendar/ical/vi.vietnamese%23holiday%40group.v.calendar.google.com/public/basic.ics`.
  Cho người dùng chọn display/query, không tự gộp ngày lễ vào lịch cá nhân ngoài ý muốn.
- Dùng parser RFC-aware (`icalendar`, `recurring-ical-events`) với cùng quy tắc múi giờ,
  DTSTART/DTEND loại trừ, sự kiện cả ngày, RRULE, EXDATE và sự kiện bị hủy như Pi.
- Không gửi danh sách sự kiện bị cắt ở 30 ngày thay cho ICS: trợ lý còn hỏi ngày xa hơn.
- Không gửi URL iCal bí mật xuống frontend hoặc trong telemetry. Pi nhận ICS đã kiểm
  tra; PC chịu trách nhiệm tải URL và bảo vệ URL đó.

### Ngôi nhà mô phỏng

Sơ đồ nhà 2D (ưu tiên SVG), phòng và vị trí thiết bị. Bật/tắt đèn mô phỏng, độ sáng/màu
nếu cần, thử lịch bật/tắt và cảm biến giả lập. Mọi dữ liệu thuộc PC, không cần Pi xử lý.
Hiển thị rõ nhãn “Mô phỏng”. Lưu trạng thái ở server để dùng từ các thiết bị khác nhau.
Không hiển thị “thiết bị thật đã bật” hoặc “cảm biến đang online”.

## 3. Phân chia trách nhiệm và mạng

```text
Điện thoại/máy tính (4G/5G hoặc Wi-Fi bất kỳ)
    │ trình duyệt → HTTPS + đăng nhập
    ▼
Cloudflare → Tunnel do cloudflared trên PC chủ động thiết lập
    ▼
PC: web + API + database + lịch gốc + mô phỏng nhà
    ▲
    │ Pi chủ động POST đến URL HTTPS công khai qua Cloudflare
    │ Bearer token thiết bị; phản hồi chứa cập nhật lịch
    │ không mở thêm cổng inbound trên Pi
    ▼
Pi: backend gương + cache lịch + MagicMirror UI + giọng nói/camera
    │ upload ảnh riêng khi bật R2
    ▼
R2 private Standard → link tải 900 giây → QR trên màn hình gương
```

PC và Pi không bắt buộc cùng LAN. PC chạy web/API và `cloudflared`, chủ động kết nối
ra Cloudflare. Browser và Pi đi vào URL HTTPS đó; không phải cài cloudflared/Tailscale
trên điện thoại hoặc Pi. Không cần chuyển tiếp cổng router. Nếu connector cùng PC,
web/API có thể chỉ bind loopback và tunnel chuyển tiếp tới đó.

“Mở từ mạng bất kỳ” không có nghĩa ai có link cũng được xem: dashboard cần đăng nhập
và chính sách cho phép người dùng được cấp quyền. Một người dùng cá nhân vẫn là phạm vi
v1; hỗ trợ nhiều thiết bị truy cập không đồng nghĩa xây hệ thống nhiều tài khoản.

Tách hai loại truy cập:

- Browser: bảo vệ bằng đăng nhập ứng dụng và/hoặc Cloudflare Access, tùy cấu hình cuối.
  Các thao tác thay đổi vẫn cần bảo vệ session/CSRF phù hợp.
- Pi: `/api/v1/mirrors/exchange` xác thực Bearer token riêng; không trả trang đăng nhập
  hoặc đòi thao tác OTP. Bản agent hiện chỉ gửi Authorization, chưa gửi các header
  Cloudflare Access service token.

Để tương thích agent hiện tại, cấu hình route/API máy-máy không bị lớp đăng nhập
browser chặn; backend PC bắt buộc kiểm tra Bearer cho mọi exchange. Chỉ tách đúng
endpoint này, không bỏ bảo vệ các API browser khác. Nếu chọn bắt buộc Cloudflare Access
service token cho Pi, phải bổ sung cấu hình/header và test phía Pi trước khi kích hoạt;
không giả định code hiện tại đã hỗ trợ. Kiểm tra đường đi qua Cloudflare thực tế để
tránh 302/HTML/challenge làm heartbeat thất bại.

Tên miền/hostname ổn định và chi phí sẽ chốt sau nghiên cứu. Ví dụ URL trong tài liệu
chỉ là placeholder, không phải tên miền đã đăng ký. Quick Tunnel chỉ là phương án
thử tạm nếu cần, không coi URL thay đổi là địa chỉ triển khai lâu dài.

Mất PC/mạng: Pi giữ lịch cuối và tiếp tục các chức năng tại chỗ; không tự quay về lịch
cũ từ URL sau khi đã có bundle managed. PC còn sống/Pi offline: vẫn xem lịch và mô
phỏng; chỉ xem số liệu Mirror cuối. PC tắt: dashboard không truy cập được.

## 4. Hợp đồng PC–Pi v1 (phải triển khai khớp)

### 4.1 Endpoint duy nhất phía PC trong v1

`POST /api/v1/mirrors/exchange`

- `Content-Type: application/json`.
- `Authorization: Bearer <DASHBOARD_DEVICE_TOKEN>`; token riêng thiết bị, >=32 ký tự
  không chứa khoảng trắng; lưu ngoài Git. Không dùng token này cho browser.
- Server so sánh token an toàn và ràng buộc với `device_id`; không chỉ tin device_id.
- HTTP 200 với JSON đúng schema là thành công. 401/403 khi sai quyền; 400/422 cho dữ
  liệu sai. Pi không follow redirect; không trả redirect tới login hay HTML 200.
- Server xử lý nhanh từ dữ liệu đã chuẩn bị. Không chờ tải Google Calendar trong
  endpoint heartbeat; refresh lịch là job riêng.
- Giao thức hiện không hỗ trợ lệnh shell, reboot, smart-home thật hoặc tải file từ Pi.

### 4.2 Request Pi gửi

Ví dụ rút gọn về số liệu, đầy đủ cấu trúc cấp cao:

```json
{
  "schema_version": 1,
  "device_id": "mirror-pi5",
  "instance_id": "random-hex-per-backend-start",
  "sequence": 1,
  "sent_at": "2026-11-21T05:00:00+00:00",
  "system": {
    "observed_at": "2026-11-21T05:00:00+00:00",
    "cpu_percent": null,
    "cpu_count": 4,
    "load_average": [0.3, 0.2, 0.1],
    "memory": {"total_bytes": 8000000000, "available_bytes": 5000000000, "used_bytes": 3000000000, "percent": 37.5},
    "swap": {"total_bytes": 1000000000, "used_bytes": 0},
    "disk": {"total_bytes": 64000000000, "used_bytes": 20000000000, "free_bytes": 44000000000},
    "uptime_seconds": 3600,
    "temperature_c": 45.2,
    "network": {"rx_bytes": 120000, "tx_bytes": 150000, "rx_bytes_per_second": null, "tx_bytes_per_second": null},
    "backend_rss_bytes": 100000000
  },
  "mirror": {
    "state": 1,
    "sub_state": "idle",
    "display_ws_clients": 1,
    "capabilities": {},
    "metrics": {}
  },
  "calendar": {
    "applied_revision": null,
    "applied_sha256": null,
    "check_updates": true,
    "last_error": null
  }
}
```

Các giá trị trên chỉ minh họa, không phải phép đo Pi thực tế. Mỗi nhóm `memory`,
`swap`, `disk`, `network` và các scalar có thể null khi không đo được.

`capabilities` lấy từ `backend/services/telemetry.py:Metrics.capabilities`, hiện gồm:
`microphone_open`, `microphone_dropped_frames`, `microphone_driver_overflows`,
`tts_player_available`, `ai_configured`, `local_stt_loaded`, `wakeword_loaded`,
`camera_constructed`, `smart_home_mode`. Schema PC nên cho phép bổ sung trường.

`metrics` là thống kê hữu hạn của backend: `requests_retained`, `errors`,
`milliseconds_from_request_start`, `milliseconds_from_wakeword`;
map mỗi stage có `count`, `p50`, `p95` (đơn vị milliseconds). Không chứa bản ghi thoại.

Lưu `received_at` bằng clock của PC. `instance_id` đổi mỗi lần backend khởi động,
không phải Linux boot ID. `sequence` tăng trong instance; dùng để bỏ heartbeat trùng
hoặc cũ, không dùng nó làm revision lịch. Có thể mất một mẫu khi mạng lỗi: v1 không
ghi queue telemetry ra đĩa và không gửi bù toàn bộ lịch sử.

### 4.3 Response PC trả

Khi không có thay đổi hoặc PC chưa có cấu hình lịch:

```json
{"schema_version": 1, "calendar_bundle": null}
```

Khi có bản mới, hoặc cần gửi lại do chưa thấy Pi ACK:

```json
{
  "schema_version": 1,
  "calendar_bundle": {
    "schema_version": 1,
    "revision": 1,
    "sources": [
      {
        "id": "personal",
        "name": "Lịch cá nhân",
        "color": "#06b6d4",
        "enabled": true,
        "display": true,
        "query": true,
        "status": "available",
        "ics": "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Personal Mirror//VI\r\nBEGIN:VEVENT\r\nUID:sample-1\r\nDTSTART;TZID=Asia/Ho_Chi_Minh:20261122T090000\r\nDTEND;TZID=Asia/Ho_Chi_Minh:20261122T100000\r\nSUMMARY:Họp cá nhân\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
      }
    ]
  }
}
```

Quy định bắt buộc:

- `schema_version` là integer 1 (không phải boolean).
- `revision` là integer dương, tăng đơn điệu và lưu bền vững trên PC. Bất kỳ thay đổi
  ICS, cờ, tên, màu hoặc trạng thái nguồn đều cần revision mới. Không reset về 1 khi
  server restart, không dùng timestamp refresh thay đổi trong cùng một revision.
- Mỗi revision bất biến. Cùng revision nhưng nội dung khác bị Pi từ chối; bản thấp hơn
  cũng bị từ chối. Muốn rollback nội dung: tạo revision cao hơn chứa nội dung cũ.
- Tối đa 16 nguồn. `id` duy nhất, regex `[A-Za-z0-9_-]{1,64}`. `name` 1–100 ký tự.
- `color` hex `#RRGGBB`. `enabled`, `display`, `query` là boolean thật, bắt buộc đủ.
- `status` thuộc `available`, `stale`, `unavailable`. ICS mỗi nguồn tối đa 256 KiB UTF-8.
  ICS rỗng chỉ được chấp nhận khi status unavailable; nguồn mới lỗi không được giả
  thành lịch rỗng available. Khi refresh lỗi và còn ICS cũ, gửi ICS cũ + stale.
- Toàn bộ response tối đa 2 MiB sau giải nén. PC nên đặt giới hạn bundle thấp hơn để
  còn chỗ cho envelope JSON. Kiểm tra cả nguồn disabled, không gửi ICS hỏng chờ bật lại.
- `sources: []` có nghĩa xóa hết lịch managed. `calendar_bundle: null` nghĩa không đổi,
  không phải xóa. Nguồn display=false/query=false vẫn được lưu để bật lại.
- Pi không tải URL trong bundle. Không nhét khóa, token, URL iCal bí mật vào metadata.
- PC lọc URL nguồn HTTPS, giới hạn dung lượng/thời gian tải, kiểm tra redirect và chặn
  truy cập địa chỉ nội bộ/metadata để tránh SSRF từ chức năng nhập link iCal.

### 4.4 ACK và tính nhất quán

1. PC lưu nguồn và bản bundle mới sau khi kiểm tra thành công.
2. Heartbeat tiếp theo nhận bundle đó.
3. Pi phân tích tất cả nguồn, ghi file tạm + fsync + atomic replace, rồi thay bản trong RAM.
4. Heartbeat tiếp theo gửi `applied_revision` và `applied_sha256` mới: đây là ACK backend.
5. PC chỉ hiển thị “Mirror đã đồng bộ” khi ACK khớp revision đang phát hành.

Pi tính SHA-256 của JSON bundle bằng Python:

```python
hashlib.sha256(json.dumps(bundle, sort_keys=True, ensure_ascii=False,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
```

FastAPI server có thể dùng đúng phép tính này. Không thêm trường thay đổi theo từng
request vào một bundle bất biến. Nếu revision khớp mà hash khác, hiển thị lỗi giao
thức, không coi là đã đồng bộ; tạo revision mới sau khi xác định dữ liệu đúng.

PC giữ gửi lại bản mới cho tới ACK. Nếu Pi chết sau ghi file nhưng trước gửi ACK,
khởi động lại sẽ đọc file và xác nhận lại. ACK là backend đã áp dụng, không phải bằng
chứng pixel màn hình đã render. Câu hỏi bắt đầu sau khi áp dụng dùng bản mới; yêu cầu
đang xử lý có thể kết thúc bằng bản trước. Thao tác hỏi không chờ PC.

Cập nhật 22/11: telemetry mỗi 1 giây; kiểm tra lịch riêng mỗi 60 giây hoặc theo lệnh làm mới. ACK gửi trong lượt exchange tiếp theo.
Pi backoff khi lỗi tối đa 60 giây; không nhận thành công >60 giây thì lịch managed
được đánh dấu stale và câu trả lời nói rõ dữ liệu đã lưu. Thời gian phát hiện có thể
trễ thêm một vòng chạy. Null bundle hợp lệ cập nhật tín hiệu liên lạc, không cập nhật
file cache. Không coi heartbeat thành công là nguồn Google đã cập nhật: PC chịu trách
nhiệm status/freshness của từng nguồn và tăng revision khi status thay đổi.

Trong v1, PC gửi ICS gốc; PC/Pi cùng dùng parser tương thích. Không hứa lịch Google
Calendar phát hành iCal ngay sau khi người dùng sửa sự kiện.

## 5. Những thay đổi phía Pi đã thực hiện

- `dashboard_agent.py`: POST outbound có Bearer, interval, timeout, response cap,
  backoff, không follow redirect; không chứa lời thoại, ảnh hay khóa trong telemetry.
- `system_monitor.py`: sampler Linux /proc/sysfs, dùng thư viện chuẩn, không thêm psutil.
  Thu thập một lần mỗi vòng, không phụ thuộc số browser đang mở dashboard.
- `dashboard_calendar.py`: nhiều nguồn ICS, revision/hash, lưu atomic,
  chống rollback/conflict, giữ bản cũ khi invalid; voice/display dùng cùng replica.
- `get_calendar_service()` chọn managed khi URL dashboard được cấu hình. Khi chưa nhận
  bundle đầu tiên, vẫn dùng nguồn `CALENDAR_ICAL_URL` cũ làm fallback cho hỏi đáp.
  Sau khi có bundle kể cả sources rỗng, không quay lại nguồn cũ.
- Module `MMM-DashboardCalendar` hiển thị tối đa 8 sự kiện của 7 ngày từ replica, cập
  nhật qua notification nội bộ của `MMM-StateControl`. Legacy module ngày lễ chỉ bị
  ẩn bằng lock riêng sau lần có dữ liệu managed đầu tiên; vẫn giữ trước đó.
- Overview được tính lại tối đa khoảng một lần/phút hoặc khi revision/kết nối đổi;
  có thể hiện một sự kiện kéo dài trên nhiều ngày. Không có tự tắt nguồn holiday fetcher
  cũ; sau nghiệm thu có thể bỏ cấu hình calendar cũ để tránh tải trùng.
- WebSocket snapshot thêm `calendar`; action nền `CALENDAR_SYNC` không gắn request_id,
  không cắt lời, không mở lại bong bóng trợ lý. GET_CALENDAR vẫn giữ widget trả lời cũ.
- `/health` vẫn yêu cầu quyền như trước, thêm `system` và `dashboard` để chẩn đoán.
  Đây là thông tin bổ trợ cục bộ; server PC nhận số liệu qua exchange, không cần poll Pi.
- Lifecycle quản lý task nền và hủy khi shutdown. Dashboard/R2 mặc định không bật.
- Cấu hình module đã thêm vào `config/config.js` cục bộ và `config/config.js.sample`.
  File config cục bộ bị Git ignore; phải chép đoạn module từ sample nếu triển khai lại.
- Các thay đổi camera/cử chỉ có sẵn trong working tree được giữ lại, không reset.

## 6. Luồng R2 riêng trên Pi

Đã bổ sung adapter tùy chọn `PHOTO_SHARE_MODE=r2`:

1. Lưu JPEG cục bộ thành công và hiện preview.
2. Hiện “Đang tải ảnh lên để tạo QR”, không hiện QR LAN thay cho QR Internet.
3. Worker nền upload một file mỗi lần; queue tối đa một file chờ; không retry tự động
   trong v1. Nếu hàng đợi đầy/mạng lỗi, giữ ảnh gốc và hiện chia sẻ thất bại.
4. Upload `STANDARD` vào prefix `mirror-temporary/`, key ngẫu nhiên, không public ACL.
5. Ký GET URL 900 giây sau upload; tạo QR PNG ngay trên Pi, không gửi link tới dịch vụ
   tạo QR bên thứ ba. Gửi `PHOTO_SHARE_READY` đúng photo_session_id.
6. Không ghi ảnh/link R2 vào dashboard. PC tắt vẫn chụp và upload R2 được nếu Pi có mạng.

Sau upload Pi không phục vụ từng lượt tải. Link có thể dùng nhiều lần trong 15 phút,
không phải one-time download; không thu hồi bản đã tải/xem. Restart backend không giữ
phiên chụp trên RAM, nhưng link cũ vẫn hết hạn theo chữ ký. UI không tự gia hạn khi
reconnect. Preview vẫn dùng thời gian tự ẩn hiện tại, không mở màn hình ảnh suốt 15 phút.

Cần thiết lập bên ngoài trước khi bật:

- Cài `requirements-photo-share.txt` vào venv (boto3).
- Tạo R2 bucket private **Standard**, không bật public bucket/domain cho bản chia sẻ.
- Token giới hạn quyền bucket cần dùng; nhập endpoint/keys vào `.env` Pi, không browser.
- Tạo lifecycle xóa prefix `mirror-temporary/` sau một ngày trên R2. Code không tự đổi
  cấu hình tài khoản/lifecycle. Xóa thực tế có thể chậm sau mốc lifecycle; link 15 phút
  không có nghĩa object bị xóa sau 15 phút.
- Đồng bộ đồng hồ Pi. Không hứa miễn phí trọn đời hoặc hóa đơn luôn bằng 0.
- Ảnh gốc vẫn theo `PHOTO_RETENTION_DAYS` riêng, mặc định giữ nguyên.

V1 đang dùng timeout upload 20 giây, kết nối SDK 3 giây/read 8 giây, một attempt.
Native I/O có thể kết thúc muộn sau timeout; kết quả muộn không được công bố, object
mồ côi nếu có do lifecycle dọn. Không tuyên bố thời gian upload/CPU/RAM đã đo thực tế.

## 7. Cấu hình Pi để kết nối PC sau khi PC sẵn sàng

Chỉ sửa `.env` khi đã biết địa chỉ thực và đã provision token ở PC. Ví dụ minh họa:

```dotenv
DASHBOARD_SERVER_URL=https://dashboard.example.com
DASHBOARD_DEVICE_ID=mirror-pi5
DASHBOARD_DEVICE_TOKEN=REPLACE_WITH_RANDOM_SECRET_AT_LEAST_32_CHARACTERS
DASHBOARD_SYNC_INTERVAL=1
DASHBOARD_CALENDAR_INTERVAL=60
DASHBOARD_ALLOW_HTTP=false
MIRROR_TIMEZONE=Asia/Ho_Chi_Minh
```

Không chép tên miền ví dụ này vào cấu hình chạy thật. URL là base, không thêm endpoint exchange
vì Pi tự nối. Token phải khớp PC; không dùng `BACKEND_TOKEN` của màn hình thay thế.
Giữ `DASHBOARD_ALLOW_HTTP=false` khi truy cập qua Cloudflare HTTPS. HTTP chỉ dành cho
kiểm thử cục bộ có chủ đích; không cấu hình URL HTTP công khai. Để tắt bridge, xóa URL
và restart backend.
Cache managed vẫn nằm trên đĩa; khi bridge tắt, backend trở về dịch vụ lịch legacy.

```dotenv
PHOTO_SHARE_MODE=r2
R2_ENDPOINT_URL=https://ACCOUNT_ID.r2.cloudflarestorage.com
R2_BUCKET=YOUR_PRIVATE_BUCKET
R2_ACCESS_KEY_ID=YOUR_KEY
R2_SECRET_ACCESS_KEY=YOUR_SECRET
```

Dashboard chưa có URL PC thật hoặc tunnel được triển khai trong công việc này. Không
coi `.env.example` là cấu hình đã kích hoạt và không chép đè `.env` cá nhân.

Cập nhật sau lần bàn giao đầu: boto3 đã được cài; upload ảnh giả lập lên R2, tải bằng
signed URL và tạo QR đã kiểm tra thành công, object thử đã xóa. Người dùng xác nhận
luồng QR đã ổn. Không in hoặc chép khóa R2 vào báo cáo. Không yêu cầu cấu hình lại R2
khi xây dashboard; lifecycle vẫn cần kiểm tra riêng, không suy ra từ kiểm thử upload.

## 8. Công việc Codex cần làm trên PC

1. Đọc tài liệu này và code Pi tương ứng trước khi đổi hợp đồng. Nếu PC chỉ có tài liệu,
   dùng chính schema trong mục 4 làm chuẩn; sao chép test/fixture để kiểm tra tương thích.
2. Xác định OS/đường dẫn PC. Không giả định đường dẫn Linux của Pi hoặc thư mục web cũ.
3. Tạo project FastAPI độc lập, cấu hình bằng env; SQLite đủ cho v1 một người dùng.
   Không thêm PostgreSQL, Redis, MQTT, Grafana hay Docker nếu không có nhu cầu cụ thể.
4. Schema lưu tối thiểu: người dùng/phiên đăng nhập, device/token hash, trạng thái nhận
   gần nhất, metrics tổng hợp có retention, nguồn lịch, ICS cache, immutable bundles,
   revision phát hành/ACK, sơ đồ/phòng/thiết bị/quy tắc mô phỏng.
5. Tách API browser khỏi API device. Bảo vệ login/session và CSRF cho thay đổi từ browser;
   không đưa device token hoặc private iCal ra JS. Dữ liệu dùng chung nằm server, không
   coi localStorage là kho cấu hình chính. Theme/filter riêng có thể giữ trong browser.
6. Implement exchange đúng mục 4, trước khi làm giao diện đẹp. Persist revision trước
   trả response; dùng transaction khi nhiều job/web request cập nhật cùng lúc.
7. Implement nguồn link/upload + job refresh giới hạn; giữ cache cũ khi lỗi. Kiểm tra
   ICS trước publish, giới hạn upload cả HTTP body và số nguồn; bảo vệ SSRF.
8. Sau khi lưu lịch, UI hiển thị phiên bản PC và phiên bản Pi đã nhận. Refresh Google
   lỗi không giả báo thành công; chờ ACK không khóa toàn bộ dashboard.
9. Xây bốn màn hình theo mục 2; không thêm năng lượng/gallery/QR. Có thể dùng SSE hoặc
   polling nhẹ giữa browser và PC; số browser không làm tăng vòng thu thập trên Pi.
10. Lưu lịch sử có giới hạn, ví dụ tổng hợp 1 phút giữ 7 ngày để khởi đầu; đây là đề xuất
    cấu hình PC, chưa có cơ sở dữ liệu lịch sử trên Pi. Không ghi toàn bộ payload mỗi giây.
11. Cài service tự chạy trên PC (systemd hoặc Windows service/task phù hợp), tránh sleep,
    sao lưu SQLite cùng ICS và revision; không log token/feed bí mật. Chuẩn bị hướng dẫn
    cloudflared tự khởi động trên PC, hostname HTTPS và tách quyền browser/device.
    Chỉ cấu hình tunnel/domain sau khi người dùng chốt điều kiện và chi phí; trước đó
    kiểm thử web/API trên localhost, không cần chờ mua domain để phát triển.
12. Kiểm tra hợp đồng bằng PC giả trước, sau đó PC–Pi thật và đo tải khi gương nghe/nói/chụp.

## 9. Nghiệm thu hai phía

- Ngoài Wi-Fi nhà vẫn mở dashboard qua HTTPS bằng trình duyệt trên điện thoại/PC khác,
  không cài VPN/Tailscale; yêu cầu đăng nhập và đúng quyền truy cập.
- Exchange qua hostname tunnel không bị redirect/challenge HTML; sai Bearer bị từ chối
  ở backend. Tách API device không làm các API browser mất bảo vệ.
- CPU/RAM/swap/nhiệt/disk hiển thị đúng đơn vị; null không thành 0; heartbeat quá hạn
  thành offline và số liệu có timestamp. Không đánh đồng client WS với màn hình sáng.
- Upload ICS/sửa nguồn tạo revision mới; Pi ACK đúng; hỏi lịch sau ACK ra nội dung mới.
- Sửa display/query có tác dụng độc lập; ngày lễ chỉ xuất hiện/được đọc theo cấu hình.
- Kiểm tra RRULE/EXDATE/RECURRENCE-ID, timezone, cả ngày, sự kiện qua nửa đêm, ngày không
  hợp lệ, nguồn lỗi, nguồn trùng, danh sách rỗng và lịch xa hơn 30 ngày.
- Bundle lỗi hoặc revision cũ/conflict bị từ chối, không mất bản lịch trước. Mất PC,
  mất mạng, restart Pi giữ lịch; restore PC không được làm revision quay lùi.
- Sai token/redirect/HTML/response quá lớn không được áp dụng. Không có secret trong
  telemetry hoặc frontend. Chỉ mở những port/ACL cần thiết.
- R2: chụp thật, upload thành công, điện thoại 4G tải đúng ảnh, không xem public bucket,
  link hết hạn không cấp mới khi reconnect. Upload lỗi không xóa ảnh gốc; queue bị giới hạn.
- R2 lifecycle kiểm tra riêng trên tài khoản; không suy ra đã bật chỉ từ code.
- So sánh tải Pi khi idle, nhận giọng nói, TTS và chụp; chưa có kết luận tăng RAM/CPU
  cho hệ thống hai máy cho tới khi đo thực tế.

## 10. Kiểm thử và trạng thái bàn giao

Code phía Pi có test `verification/backend/test_dashboard.py` dùng PC HTTP giả trên localhost,
bao gồm ACK vòng tiếp theo, retry, dữ liệu lỗi, cache sau restart, recurrence, cờ query/
display, atomic write, số liệu /proc và worker R2 mock. Frontend có regression riêng.
Không gọi Internet hoặc dùng thiết bị thật trong các test này.

Lệnh kiểm tra trong repo Pi:

```bash
.MMenv/bin/python -m unittest discover -s verification/backend
for suite in verification/frontend/*.cjs; do node "$suite" || exit 1; done
npm --prefix frontend run config:check
```

Trạng thái hoàn tất chỉ áp dụng cho mã phía Pi và tài liệu, không phải dashboard PC hoặc
Cloudflare Tunnel đã được triển khai. R2 có trạng thái cập nhật riêng ở mục 7.
Đọc phần báo cáo kết quả kiểm thử
cuối phiên để biết giới hạn thực nghiệm; lần triển khai PC phải chạy lại nghiệm thu.

### Kết quả kiểm tra trong phiên bàn giao đầu (trước cấu hình R2)

- Backend: **223 tests, OK**, có localhost HTTP/WebSocket giả lập và 12 test mới cho
  dashboard/replica/monitor/R2. Quyền socket localhost cần môi trường kiểm thử ngoài sandbox.
- Frontend: **6 file kiểm thử, tất cả pass**, có 3 tình huống mới về lịch thường trực,
  QR pending/hết hạn và cập nhật nền không ảnh hưởng voice state.
- `npm --prefix frontend run config:check`: cấu hình cục bộ và cấu trúc module hợp lệ.
- Chưa chạy server PC thật, chưa đo tải Pi khi bật bridge, chưa thử tunnel từ Internet,
  upload R2 thật, tải bằng điện thoại hoặc lifecycle. Không sửa `.env` thật và không
  restart ứng dụng/hardware trong phiên này.

### Cập nhật quyết định truy cập từ xa

Người dùng đã chọn hướng URL HTTPS qua Cloudflare Tunnel, đăng nhập bằng trình duyệt,
thay cho Tailscale riêng tư. Chỉ sửa báo cáo trong lần cập nhật này; không đổi hợp đồng
exchange v1, không sửa agent hay `.env`, không cài tunnel hoặc mua dịch vụ. Chi phí và
tên miền để người dùng nghiên cứu sau; không có cam kết gói miễn phí trọn đời.

### Cập nhật giao tiếp 22/11/2026: tách telemetry và lịch

Pi thêm `calendar.check_updates` (boolean) vào request exchange. PC phải nhận
trường này: false thì chỉ nhận telemetry/ACK và trả `calendar_bundle: null`;
true thì so revision/hash để trả lịch mới nếu cần. Thiếu trường này coi như true
để tương thích Pi cũ. Không dùng nhịp telemetry 1s để tải nguồn iCal hoặc tăng
revision; giới hạn lưu lịch sử và rate limit cần phù hợp nhịp mới.

Pi yêu cầu lịch lúc khởi động, sau mỗi 60s kể từ kiểm tra thành công, hoặc ngay
khi người dùng nói “cập nhật lịch”, “làm mới lịch”, “đồng bộ lịch”, “tải lại lịch”.
Câu hỏi xem lịch dùng cache, không kiểm tra mạng. Lệnh làm mới chỉ đồng bộ bản
PC đang giữ, không ép PC tải lại nguồn iCal. Chưa thay đổi/kiểm thử server PC thật;
cần triển khai cờ này ở PC để tránh gửi thừa bundle qua mạng mỗi giây.
