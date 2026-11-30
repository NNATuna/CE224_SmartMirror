# Danh mục action và luồng xử lý của Smart Mirror

Tài liệu mô tả cách backend Python nhận yêu cầu, thực hiện tác vụ và gửi kết quả cho MagicMirror. Các gói JSON minh họa cấu trúc dữ liệu. ID, ngày, nhiệt độ và nội dung phản hồi tùy từng lần chạy.

## Tra nhanh 13 action

| Nhóm | Mã action | Nơi xử lý chính |
| --- | --- | --- |
| Hỏi đáp | `NONE` | Luật cục bộ hoặc Groq/Gemini tạo nội dung. Backend hiển thị và đọc câu trả lời. |
| Giờ, ngày và ngày lễ | `GET_TIME`, `GET_DATE`, `COUNTDOWN_HOLIDAY` | Đồng hồ và bảng ngày lễ trên Pi. `GET_DATE` trả ngày diễn ra, còn `COUNTDOWN_HOLIDAY` tính số ngày còn lại. |
| Lịch cá nhân | `GET_CALENDAR`, `REFRESH_CALENDAR` | Xem lịch từ dữ liệu iCalendar hoặc bản sao Dashboard. Làm mới lịch gọi máy chủ Dashboard khi có kết nối được cấu hình. |
| Thời tiết | `SHOW_WEATHER` | Open-Meteo cung cấp dữ liệu hiện tại và dự báo theo ngày. |
| Ảnh và camera | `SEARCH`, `TAKE_PHOTO`, `CANCEL_PHOTO` | `SEARCH` tìm ảnh web hoặc dùng Gemini Vision tùy `target`. Hai action còn lại mở hoặc hủy phiên chụp ảnh. |
| Điều khiển | `PLAY_MEDIA`, `SMART_HOME`, `SYSTEM` | Điều khiển trình phát nhạc, thiết bị nhà thông minh, màn hình và âm lượng. |

Khi đọc log hoặc kết quả kiểm thử, đối chiếu **mã NLU**, **sự kiện WebSocket** và **kết quả tác vụ**. Chẳng hạn router trả `SHOW_WEATHER`, backend gửi `WEATHER_RESULT` chứa dữ liệu, rồi phát `NONE` chứa câu trả lời để hiện và đọc. `NONE` trong gói WebSocket vì vậy cũng xuất hiện khi một tác vụ đã được định tuyến đúng. Các lệnh như chụp ảnh trong preview hoặc dừng nói có thể được controller xử lý trước NLU.

Trong đợt đo 112 tệp WAV/MP3 của 39 câu lệnh, **103/112** tệp có action đúng và **92/112** đạt tiêu chí chức năng. Ví dụ thời tiết đúng action **10/10** nhưng đạt **5/10** sau khi kiểm tra cả địa điểm, ngày và phạm vi dự báo. [Kết quả theo tệp và đối chứng văn bản](KetQuaKiemThuGiongNoi.md)

## 1. Từ giọng nói đến kết quả

```mermaid
flowchart LR
    A["Mic, Hey Mirror và VAD"] --> B["HybridSTT → văn bản"]
    B --> C["ConversationController"]
    C --> D{"Lệnh đặc biệt?"}
    D -->|Có| E["Đánh thức, camera, dừng nói hoặc kể chuyện"]
    D -->|Không| F["NLU cục bộ → Groq → Gemini → phản hồi dự phòng"]
    F --> G["Kiểm tra action và tham số"]
    G --> H["ActionDispatcher → hàm, thiết bị hoặc API"]
    E --> I["WebSocket và TTS"]
    H --> I
    I --> J["MagicMirror hiển thị, Pi phát tiếng"]
    J -->|Khi luồng cần xác nhận| K["WebSocket server xử lý lệnh client"]
    K --> I
```

1. **Thu âm.** `RealMicrophone` dùng `sounddevice` để thu âm, openWakeWord với mô hình `hey_mirror.onnx` để phát hiện “Hey Mirror” và VAD dựa trên biên độ RMS để tìm điểm kết thúc câu. Callback của micro chuyển transcript đến `handle_user_prompt()`. [Bộ thu âm](../backend/voice/audio_recorder.py), [Wake word](../backend/voice/wakeword.py), [Điều phối micro](../backend/controllers/microphone_controller.py)
2. **STT.** Với `STT_PROVIDER=auto`, `HybridSTT` thử Groq Whisper Large v3 khi có khóa, rồi Google Web Speech qua `SpeechRecognition`, rồi Zipformer INT8 cục bộ qua sherpa-onnx nếu các nhánh trước thất bại. Gemini STT được thử khi chọn `STT_PROVIDER=gemini`. Kết quả là văn bản đã làm sạch và thời gian xử lý STT. [STT](../backend/voice/stt_service.py), [Zipformer](../backend/voice/local_stt.py)
3. **NLU.** `AIEngine.process_user_input()` thử `fast_intent()` cho yêu cầu rõ ràng. Với câu hỏi mở hoặc mẫu câu chưa rõ, router thử Groq Chat Completions (`qwen/qwen3.8-27b`, dự phòng `openai/gpt-oss-20b`) rồi Gemini GenAI SDK (`gemini-3.5-flash-lite`, `gemini-3.5-flash`). Nếu chưa có kết quả hợp lệ, router trả phản hồi cục bộ. Trường nội bộ `_tier` cho biết nhánh đã xử lý khi có. [Router NLU](../backend/ai/gemini_router.py), [Luật cục bộ và bộ kiểm tra](../backend/ai/intent_policy.py)
4. **Thực thi và phản hồi.** `validate_intent()` kiểm tra mã và tham số. `dispatch_action()` gọi hàm nghiệp vụ. Backend gửi gói sự kiện cho MagicMirror qua WebSocket, địa chỉ mặc định trong cấu hình mẫu là `ws://127.0.0.1:8085`. Khi cần đọc thành tiếng, `TTSService` lấy MP3 cache hoặc tổng hợp tiếng Việt qua gTTS, rồi gọi trình phát trên Pi như `mpv`, `ffplay` hoặc `cvlc`. [Dispatcher](../backend/controllers/action_dispatcher.py), [WebSocket](../backend/transport/websocket_server.py), [TTS](../backend/voice/tts_service.py), [Cấu hình mẫu](../backend/.env.example)

## 2. Toàn bộ 13 action NLU

Cột JSON minh họa đối tượng giữa router và dispatcher. Nhiều action dùng `response_text: ""` trong đối tượng NLU vì backend cần thực hiện tác vụ trước khi soạn câu trả lời. Kết quả thực tế còn phụ thuộc transcript, cấu hình và dữ liệu từ dịch vụ.

| Action | Câu lệnh mẫu và JSON NLU | Hàm, công cụ hoặc dịch vụ được gọi | Kết quả gửi đến MagicMirror |
| --- | --- | --- | --- |
| `NONE` | “Xin chào” → `{"action":"NONE","response_text":"Chào bạn!"}` | `ai_speak()`. Nội dung có thể đến từ luật cục bộ, thư viện câu chuyện cười, câu hỏi qua Groq/Gemini hoặc phản hồi dự phòng. | `NONE` kèm `response_text` để hiện bong bóng, rồi các sự kiện TTS nếu bắt đầu phiên đọc. |
| `GET_TIME` | “Mấy giờ rồi?” → `{"action":"GET_TIME"}` | `local_now()` dùng đồng hồ hệ thống và `MIRROR_TIMEZONE`, định dạng `%H:%M`. | `NONE` kèm câu như “Bây giờ là 21:05.” và luồng TTS. |
| `GET_DATE` | “Ngày mai thứ mấy?” → `{"action":"GET_DATE","query":"ngày mai thứ mấy"}`. “Tết Nguyên Đán là ngày nào?” → `{"action":"GET_DATE","holiday_id":"tet_nguyen_dan"}`. | `parse_target_date()` giải ngày thông thường. Khi có `holiday_id`, `holiday_result()` tra lịch ngày lễ trên Pi. | `NONE` kèm thứ và ngày/tháng/năm, hoặc thông báo ngày không hợp lệ, rồi TTS. |
| `COUNTDOWN_HOLIDAY` | “Còn bao nhiêu ngày nữa đến Tết?” → `{"action":"COUNTDOWN_HOLIDAY","holiday_id":"tet_nguyen_dan"}` | `holiday_result()` dùng cùng bảng ngày lễ với `GET_DATE` và tính `(target - today).days`. Có thể nhận `holiday_year` khi người dùng nêu năm cụ thể. | Dispatcher bổ sung `holiday`, `target_date` và `days_left` nếu phù hợp, rồi gửi `NONE` kèm câu trả lời. |
| `GET_CALENDAR` | “Lịch hôm nay” → `{"action":"GET_CALENDAR","query":"lịch hôm nay"}` | `get_calendar_service().get_schedule_payload()` đọc bản sao Dashboard trên Pi hoặc dữ liệu iCalendar, lọc sự kiện theo ngày. | `GET_CALENDAR` kèm `status`, `date_label`, `target_date`, `count`, `events`, `response_text`. UI mở widget lịch, backend có thể đọc kết quả. |
| `REFRESH_CALENDAR` | “Cập nhật lịch” → `{"action":"REFRESH_CALENDAR"}` | `DashboardAgent.refresh_calendar()` buộc trao đổi với máy chủ Dashboard và áp dụng bản lịch nếu có. | Đối tượng trả về của dispatcher bổ sung `success` và `response_text`. UI nhận bong bóng `NONE` để xác nhận hoặc báo lỗi, và có thể nhận `CALENDAR_SYNC` để cập nhật lịch thường trực. |
| `SHOW_WEATHER` | “Thời tiết ở Hà Nội” → `{"action":"SHOW_WEATHER","query":"Hà Nội"}` | `get_weather_payload()` tìm tọa độ địa phương hoặc gọi Open-Meteo Geocoding, rồi gọi Open-Meteo Forecast. | `WEATHER_RESULT` chứa địa điểm, mốc quan trắc, dữ liệu và `status`. `NONE` mang câu để hiện bong bóng và đọc qua TTS. |
| `SEARCH` | “Tìm ảnh sư tử” → `{"action":"SEARCH","target":"web_image","query":"sư tử"}`. “Đây là cái gì?” → `{"action":"SEARCH","target":"camera"}`. | `web_image` gọi `search_web_image()`, có thể tra Gemini để bổ sung tri thức và tìm ảnh qua Wikipedia/Wikimedia hoặc Bing. `camera` gọi `search_camera_vision()`, lấy ảnh từ client hoặc OpenCV rồi gửi Gemini Vision. | Ảnh web trả `SEARCH` chứa `status`, `query`, `image_url` và nội dung thẻ. Vision gửi yêu cầu `SEARCH` với `target:"camera"`, sau đó trả `VISION_RESULT`. |
| `TAKE_PHOTO` | “Mở camera” → `{"action":"TAKE_PHOTO","countdown":3}` | `take_photo()` mở phiên xem trước qua `open_photo_preview()`. Client dùng camera trình duyệt. Backend có OpenCV làm dự phòng. | `OPEN_PHOTO_PREVIEW` để mở camera. Khi có tín hiệu chụp, luồng phát `START_PHOTO_COUNTDOWN`, `PHOTO_STATE` và kết thúc bằng `PHOTO_CAPTURED` hoặc `PHOTO_FAILED`. |
| `CANCEL_PHOTO` | “Hủy chụp ảnh” → `{"action":"CANCEL_PHOTO"}` | `cancel_photo_mode()` kết thúc phiên đang hoạt động, hủy tác vụ và giải phóng trạng thái chụp. Câu hủy khi đang mở preview thường được controller xử lý trước NLU. | `CANCEL_PHOTO` kèm `photo_session_id`, `photo_state:"cancelled"` và `text` khi có phiên phù hợp. UI đóng camera. |
| `PLAY_MEDIA` | “Mở bài Lạc Trôi của Sơn Tùng” → `{"action":"PLAY_MEDIA","state":"playing","title":"Lạc Trôi","artist":"Sơn Tùng"}`. “Tắt nhạc” → `{"action":"PLAY_MEDIA","state":"stopped"}`. | `play_media()` chọn nguồn cục bộ hoặc trực tuyến và điều khiển `mpv` trên máy chạy backend. | `PLAY_MEDIA` báo đang mở bài. `MEDIA_STATE` cập nhật trạng thái dựa trên sự kiện từ `mpv`. |
| `SMART_HOME` | “Bật đèn phòng khách” → `{"action":"SMART_HOME","devices":[{"name":"Đèn phòng khách","status":"ON"}]}` | `update_smart_home()` dùng adapter mô phỏng hoặc adapter HTTP theo `SMART_HOME_MODE`. Adapter HTTP gửi `POST` và đọc lại `GET`. | `SMART_HOME` kèm `status`, `source`, trạng thái thiết bị và `response_text`. Backend đọc kết quả qua TTS. |
| `SYSTEM` | “Tắt màn hình” → `{"action":"SYSTEM","state":0}`. “Tăng âm lượng” → `{"action":"SYSTEM","volume_delta":0.1}`. “Đặt âm lượng 35%” → `{"action":"SYSTEM","volume":0.35}`. | `set_state()` gọi `DisplayManager` cho màn hình. `VolumeControl.change()` dùng `wpctl` hoặc `pactl` cho bộ trộn âm thanh của Pi. | Màn hình nhận gói trạng thái `{"state":0}` hoặc `{"state":1}`. Âm lượng trả `VOLUME_RESULT` kèm kết quả đọc lại và `NONE` để thông báo bằng lời. |

Mã nguồn đối chiếu cho toàn bộ danh mục gồm [allowlist NLU](../backend/ai/intent_policy.py), [luồng thực thi](../backend/controllers/action_dispatcher.py) và [các nhánh UI](../frontend/modules/MMM-StateControl/MMM-StateControl.js).

## 3. Chi tiết các luồng có nhiều bước

### Hỏi giờ, hỏi ngày và ngày lễ

- `GET_TIME` đọc giờ hiện tại. `GET_DATE` nhận các biểu thức như “hôm nay”, “ngày mai”, thứ trong tuần hoặc ngày cụ thể theo khả năng của router và bộ phân tích ngày. Phần phân tích ngày dùng `datetime`, còn múi giờ mặc định là `Asia/Ho_Chi_Minh`. [Hàm ngày giờ](../backend/utils/dates.py)
- `GET_DATE` và `COUNTDOWN_HOLIDAY` dùng chung bảng ngày lễ. Bảng Tết Nguyên Đán, Giỗ Tổ Hùng Vương và Trung Thu có dữ liệu theo năm 2025–2030. Khi bảng thiếu mốc được hỏi, kết quả có `status:"unavailable"` và gương đọc thông báo. [Dịch vụ ngày lễ](../backend/services/holiday_service.py)
- **Cách chọn luồng ngày lễ.** “Tết Nguyên Đán là ngày bao nhiêu?” chọn `GET_DATE`, ví dụ trả ngày 06/02/2027 với mốc thử 25/11/2026. “Còn bao nhiêu ngày nữa đến Tết?” chọn `COUNTDOWN_HOLIDAY`. Câu hỏi về ý nghĩa hoặc nguồn gốc đi qua LLM và có thể trả `NONE` kèm phần giải thích. [Luật NLU](../backend/ai/intent_policy.py), [Dịch vụ ngày lễ](../backend/services/holiday_service.py)

### Lịch và thời tiết

- **Xem lịch.** Khi có `DASHBOARD_SERVER_URL`, backend đọc lịch từ `DashboardCalendar`, bản sao cục bộ trên Pi. Nếu dùng iCalendar, `CalendarService` nhận nguồn .ics theo cấu hình, có cache và xử lý lịch lặp với `icalendar` và `recurring_ical_events`. Trạng thái giúp UI phân biệt lịch khả dụng, lịch cũ, nguồn lỗi và ngày không hợp lệ. [Dịch vụ lịch](../backend/services/calendar_service.py), [Bản sao Dashboard](../backend/services/dashboard_calendar.py)
- **Làm mới lịch.** Dashboard agent gọi `POST /api/v1/mirrors/exchange` trên máy chủ đã cấu hình, yêu cầu kiểm tra lịch và áp dụng bundle nếu server gửi phiên bản mới. Nhánh thoại xác nhận sau khi trao đổi hoàn tất. Khi đồng bộ thất bại, hệ thống thông báo và giữ dữ liệu lưu. `CALENDAR_SYNC` chuyển thành notification `MIRROR_CALENDAR_SYNC` cho module lịch thường trực. [Dashboard agent](../backend/services/dashboard_agent.py), [MMM-DashboardCalendar](../frontend/modules/MMM-DashboardCalendar/MMM-DashboardCalendar.js)
- **Thời tiết.** Backend dùng danh sách địa danh/tọa độ cục bộ trước khi thử geocoding. Ưu tiên nhiệt độ/độ ẩm hiện tại cho câu hỏi hiện tại. Câu hỏi dự báo hoặc hỏi mưa lấy nhiệt độ thấp/cao và xác suất mưa từ dữ liệu theo ngày. Gói `WEATHER_RESULT` có trạng thái `available`, `stale` hoặc `unavailable`. [Dịch vụ thời tiết](../backend/services/weather_service.py)

### Tìm ảnh web và nhận diện ảnh bằng camera

- **Ảnh web.** Luật cục bộ so khớp lệnh bằng bản chuẩn hóa rồi đưa từ khóa tiếng Việt gốc có dấu vào `query`. Ví dụ “tìm ảnh con hổ” giữ `query:"con hổ"`. Dịch vụ có thể bỏ lượng từ để tra “hổ” trên Wikipedia hoặc “hình ảnh hổ” trên Bing tiếng Việt. Nếu có từ khóa tiếng Anh từ bước làm giàu, một tuyến Bing riêng có thể dùng từ khóa đó. URL ảnh tìm qua dịch vụ được kiểm tra trước khi trả thẻ. Khi không tìm được ảnh, `SEARCH` trả `status:"unavailable"`. [Luật trích xuất](../backend/ai/intent_policy.py), [Dịch vụ ảnh web](../backend/services/image_search_service.py)
- **Vision.** Khi có frontend kết nối, backend gửi `{"action":"SEARCH","target":"camera"}`. UI mở preview, chụp khung hình và gửi `CLIENT_VISION_FRAME` kèm `request_id`. Nếu UI không lấy được khung, nó gửi `TRIGGER_BACKEND_VISION` để backend dùng OpenCV. Backend xác thực ảnh, lưu tạm trong lúc xử lý, có thể thu nhỏ ảnh rồi gửi Gemini 3.5 Flash-Lite hoặc Flash dự phòng. Kết quả JSON gồm `detections:[{"label":"Cốc đỏ"}]` và `summary`. UI nhận `VISION_RESULT` với `status:"available"`, `"empty"` hoặc `"unavailable"`, còn TTS đọc tóm tắt. [Điều phối Vision](../backend/services/photo_service.py), [Gemini Vision](../backend/ai/gemini_router.py), [Luồng camera frontend](../frontend/modules/MMM-StateControl/MMM-StateControl.js)

### Chụp ảnh, cử chỉ và QR

1. `TAKE_PHOTO` tạo phiên và gửi `OPEN_PHOTO_PREVIEW`. Khi có UI, một client sở hữu phiên. Client báo `PHOTO_PREVIEW_READY` kèm `success`. Nếu mở camera trình duyệt thất bại, phiên vẫn có thể dùng backend để chụp.
2. Trong trạng thái `previewing`, câu “chụp ảnh” kích hoạt đếm ngược 3 giây. Nếu cấu hình cử chỉ bật, UI gửi `PHOTO_GESTURE_FRAME` với JPEG. Bộ dò bàn tay MediaPipe qua ONNX kiểm tra vị trí và thời gian giữ tay. Backend trả `PHOTO_GESTURE_RESULT` với `region`, `progress`, `remaining` khi có dữ liệu. Giữ tay đúng vùng có thể bắt đầu đếm ngược theo cấu hình hoặc hủy phiên.
3. Backend gửi `START_PHOTO_COUNTDOWN`. UI báo `PHOTO_CAPTURE_STARTED` rồi gửi `CLIENT_PHOTO_CAPTURED` hoặc `TRIGGER_BACKEND_CAPTURE`. Nếu phiên do backend chụp, backend gọi OpenCV để lấy JPEG.
4. Backend kiểm tra JPEG, dung lượng ổ đĩa và lưu ảnh theo phiên. `PHOTO_CAPTURED` mang `filename`, `image_url`, `photo_url`, `qr_url` khi có. Gói này phát sau khi lưu thành công. Lỗi lưu hoặc chụp phát `PHOTO_FAILED`. Hủy chủ động hoặc hết giờ chờ phát `CANCEL_PHOTO`.
5. Chế độ chia sẻ `local` dùng URL ảnh, trang xem và QR qua HTTP của Pi. Với `PHOTO_SHARE_MODE=r2`, ảnh được lưu cục bộ trước, worker dùng `boto3` tải ảnh lên Cloudflare R2 rồi tạo URL ký sẵn và QR. `PHOTO_SHARE_READY` báo `available` hoặc `failed`; bộ tải lên đặt hạn URL là 900 giây.

Các thành phần của luồng gồm [phiên chụp ảnh](../backend/services/photo_service.py), [cử chỉ](../backend/services/photo_gesture.py), [camera OpenCV](../backend/hardware/camera_service.py), [chia sẻ R2](../backend/services/photo_sharing.py) và [máy chủ ảnh/QR](../backend/transport/http_server.py).

### Nhạc, Smart Home và hệ thống

- **Nhạc.** `PLAY_MEDIA.state` nhận `playing`, `paused`, `resume`, `stopped` và các bí danh `pause`, `stop`. Backend phát tệp cục bộ trực tiếp hoặc đọc cache và nhạc online qua `/stream_music?id=...`. Giao diện hiển thị trạng thái từ `MEDIA_STATE` và snapshot kết nối. [Nhạc](../backend/services/media_service.py), [HTTP stream](../backend/transport/music_stream.py)
- **Smart Home.** Chế độ mặc định `simulated` trả `status:"simulated"`. Chế độ `http` dùng danh sách thiết bị và trạng thái cho phép trong `SMART_HOME_CONFIG`, gửi `POST {"status":"ON"}` hoặc giá trị được cấu hình rồi gửi `GET` đối chiếu. Các trạng thái đích mà NLU chấp nhận gồm `ON`, `OFF`, `LOCKED`, `UNLOCKED` và nhiệt độ từ `16°C` đến `30°C`. [Adapter Smart Home](../backend/services/smart_home.py), [Kiểm tra tham số](../backend/ai/intent_policy.py)
- **Màn hình.** `state:0` là ngủ, `state:1` là hoạt động. Backend cập nhật trạng thái logic và gửi cho UI, rồi thử bật/tắt màn hình bằng `wlopm`, `xset dpms` hoặc `vcgencmd display_power` trên Linux. Gói `state` thể hiện trạng thái logic của gương. [Trạng thái gương](../backend/controllers/state_controller.py), [Màn hình](../backend/hardware/display_manager.py)
- **Âm lượng.** Action `SYSTEM` mang đúng một trong `state`, `volume`, `volume_delta`. `volume` từ 0 đến 1, ví dụ `0.35` là 35%. `volume_delta` từ -1 đến 1, ví dụ `0.1` là tăng 10 điểm phần trăm. Backend đặt mức âm, đọc lại bộ trộn và trả `VOLUME_RESULT` với `success`, `volume` hoặc `error`, thường kèm `scope:"system_local"`. [Âm lượng hệ thống](../backend/hardware/volume_control.py)

## 4. Các nhánh do controller xử lý

| Tình huống | Hàm hoặc công cụ | Kết quả |
| --- | --- | --- |
| Wake word “Hey Mirror” | Mô hình openWakeWord gọi `handle_wakeword_triggered()`. Controller hủy yêu cầu cũ, đánh thức màn hình nếu đang ngủ và bật lắng nghe. | `WAKEWORD_TRIGGERED` rồi `LISTEN`. Backend tạm dừng nhạc, giao diện phát tiếng báo. Khi transcript chỉ chứa wake word, controller có thể trả đối tượng `WAKEWORD_LISTEN` và phát `LISTEN` cho UI. |
| Nói “chụp ảnh” khi đang xem trước | Controller gọi `start_photo_countdown(3)` trong phiên chụp hiện tại. | Trả đối tượng `START_PHOTO_COUNTDOWN`, phát sự kiện đếm ngược nếu phiên ở trạng thái `previewing`. |
| Nói “hủy” trong phiên camera | Controller ưu tiên `cancel_photo_mode()` theo ngữ cảnh camera. | Trả `CANCEL_PHOTO` và đóng phiên. |
| Dừng nói hoặc người dùng bấm ngắt | `stop_speaking()` dừng TTS và hủy công việc của yêu cầu đang chạy. Wake word cũng có thể ngắt công việc cũ. | UI nhận `STOP_SPEAKING` và chuyển về `idle`. Lời gọi bị hủy có thể trả `CANCELLED`. |
| Kể một câu chuyện | Controller nhận diện câu yêu cầu kể chuyện, gọi `stream_ai_story()` và `AIEngine.stream_response()` qua Google GenAI SDK. Thử Flash trước và Flash-Lite dự phòng khi chưa phát đoạn nào và lỗi cho phép thử lại. Tách nội dung thành câu để TTS đọc dần. | `STREAM_START` → nhiều `STREAM_CHUNK` → `STREAM_FINISH` với `status:"finished"` hoặc `"error"`. Đối tượng trả về của hàm có `action:"NONE"` và `response_text` đã tích lũy. |
| Câu “kể chuyện cười” | Luật `fast_intent()` chọn một câu chuyện trong `OFFLINE_JOKES`. | NLU trả `NONE` với nội dung câu chuyện và backend đọc như phản hồi thông thường. |
| Yêu cầu hết hạn hoặc tác vụ lỗi | `_run_request()` quản lý phiên, ID, deadline và hủy tác vụ. | Yêu cầu còn hiệu lực có thể phát `REQUEST_FAILED` kèm `reason:"timeout"` hoặc `"service_error"`. Khi yêu cầu bị thay thế hoặc hủy, hàm có thể trả `CANCELLED`. |

[Mã điều phối hội thoại](../backend/controllers/conversation_controller.py), [Mã wake word](../backend/controllers/microphone_controller.py), [Luồng Gemini](../backend/ai/gemini_router.py)

## 5. Danh mục thông điệp WebSocket

`broadcast()` thêm `version:1`, số thứ tự `seq` và `request_id` khi gói thuộc một yêu cầu. `speech_id`, `photo_session_id` và `playback_id` dùng để gắn thông điệp đúng tác vụ. Gói giao thức như `ACK` có thể đi trực tiếp qua outbox. Ví dụ gói gửi yêu cầu mở camera Vision và gói client phản hồi bằng ảnh mẫu:

```json
{"version":1,"seq":27,"request_id":"r1","action":"SEARCH","target":"camera"}
```

```json
{"version":1,"message_id":"client:1","request_id":"r1","action":"CLIENT_VISION_FRAME","data_url":"data:image/jpeg;base64,..."}
```

[Định dạng lệnh](../backend/transport/protocol.py), [Gửi và nhận WebSocket](../backend/transport/websocket_server.py), [SocketClient](../frontend/modules/MMM-StateControl/js/core/SocketClient.js)

### Backend → MagicMirror

| Action hoặc dạng gói | Nội dung |
| --- | --- |
| `WAKEWORD_TRIGGERED`, `LISTEN`, `THINK`, `IDLE` | Các mốc đánh thức, lắng nghe, suy nghĩ và trở về trạng thái nghỉ. |
| `NONE` | Bong bóng phản hồi, trường `response_text`. |
| `TTS_STARTED`, `TTS_FINISHED`, `TTS_ERROR` | Vòng đời phiên đọc, gắn `speech_id`. |
| `STOP_SPEAKING`, `REQUEST_FAILED` | Ngắt phiên đọc/tác vụ hoặc trả thông báo xử lý thất bại. |
| `STREAM_START`, `STREAM_CHUNK`, `STREAM_FINISH` | Nội dung kể chuyện theo từng phần và trạng thái cuối. |
| `GET_CALENDAR`, `CALENDAR_SYNC` | Kết quả truy vấn ngày yêu cầu và bản lịch tổng quan cập nhật từ Dashboard. |
| `WEATHER_RESULT`, `VOLUME_RESULT` | Dữ liệu có cấu trúc cho thời tiết và kết quả chỉnh âm lượng. Phản hồi bằng lời đi qua `NONE`. |
| `SEARCH`, `VISION_RESULT` | Thẻ ảnh web, yêu cầu chụp khung camera hoặc kết quả gắn nhãn vật thể. |
| `PLAY_MEDIA`, `MEDIA_STATE`, `SMART_HOME` | Thông báo mở bài, trạng thái trình phát backend và kết quả điều khiển nhà thông minh. |
| `OPEN_PHOTO_PREVIEW`, `PHOTO_STATE`, `START_PHOTO_COUNTDOWN` | Mở preview, chuyển trạng thái và báo số giây đếm ngược. |
| `PHOTO_GESTURE_RESULT` | Kết quả dò bàn tay hoặc trạng thái `reset`, `inactive`, `unavailable`. |
| `PHOTO_CAPTURED`, `PHOTO_FAILED`, `CANCEL_PHOTO`, `PHOTO_SHARE_READY` | Kết quả lưu/chia sẻ ảnh hoặc kết thúc phiên chụp. |
| `ACK`, `PROTOCOL_ERROR`, `COMMAND_ERROR` | Xác nhận đã xử lý/trùng lệnh, lỗi định dạng hoặc lỗi xử lý lệnh client. |
| `{"state":0}`, `{"state":1}` | Trạng thái màn hình, có thể kèm `subState` hoặc `text`. |
| `{"snapshot":true,...}` | Ảnh chụp trạng thái khi client kết nối, có thể chứa thông tin job, TTS, nhạc, ảnh, nhà thông minh và lịch. |
| `{"type":"amplitude","value":0.42}` | Mức biên độ để UI vẽ sóng âm. |

Frontend còn nhận tên tương thích `SPEAK`, `CHAT`, `LISTENING`, `THINKING`, `INTERRUPT`, `SYSTEM` và `TAKE_PHOTO`. Các cột kết quả ở mục 2 và mục 4 ghi tên được phát trong luồng backend hiện tại. [Bộ xử lý action phía UI](../frontend/modules/MMM-StateControl/MMM-StateControl.js)

### MagicMirror → backend

| Action | Dữ liệu chính và tác dụng |
| --- | --- |
| `AUTH` | Gói đầu xác thực bằng `token` khi backend yêu cầu token. |
| `PING` | Lệnh giao thức được backend chấp nhận. |
| `UI_APPLIED` | Có `seq` và `phase:"feedback"` hoặc `"result"`, dùng để ghi nhận mốc UI áp dụng thông điệp. |
| `PHOTO_PREVIEW_READY` | `photo_session_id`, `success`. Báo kết quả mở camera trình duyệt. |
| `PHOTO_CAPTURE_STARTED` | `photo_session_id`. Báo bắt đầu chụp sau đếm ngược. |
| `CLIENT_PHOTO_CAPTURED` | `photo_session_id`, `data_url`. Gửi JPEG cho backend xác thực và lưu. |
| `TRIGGER_BACKEND_CAPTURE` | `photo_session_id`. Yêu cầu chuyển sang camera OpenCV của backend. |
| `PHOTO_GESTURE_FRAME` | `photo_session_id`, `frame_id`, `view_id`, `data_url`. Gửi ảnh JPEG để dò tay. |
| `CANCEL_PHOTO` | `photo_session_id`. Hủy phiên chụp mà client sở hữu. |
| `CLIENT_VISION_FRAME` | `request_id`, `data_url`. Gửi khung camera để Gemini Vision phân tích. |
| `TRIGGER_BACKEND_VISION` | `request_id`. Yêu cầu backend dùng camera của Pi để lấy khung Vision. |
| `STOP_SPEAKING`, `INTERRUPT`, `STOP_TTS` | Ba tên lệnh cùng đi vào `stop_speaking()`. |

### Các đường HTTP đi kèm

| Đích | Bên gọi và mục đích |
| --- | --- |
| `/health` | Công cụ vận hành kiểm tra tình trạng backend HTTP. |
| `/`, `/gallery`, `/view/{filename}`, `/photo/{filename}`, `/qr/{filename}` | Client truy cập thư viện, trang xem, JPEG hoặc QR của ảnh đã lưu theo chế độ truy cập được cấu hình. |
| `/stream_music?id=...` | Trình phát backend đọc audio đã cache hoặc được chuyển tiếp từ nguồn trực tuyến. |
| `POST /api/v1/mirrors/exchange` | Dashboard agent trên Pi gửi báo cáo và kiểm tra cập nhật lịch với máy chủ Dashboard. |

[Các route HTTP của Pi](../backend/transport/http_server.py), [Trao đổi với Dashboard](../backend/services/dashboard_agent.py)
