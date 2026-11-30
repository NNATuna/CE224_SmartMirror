# Các lỗi và hạng mục cải thiện Smart Mirror

Ngày tổng hợp: **18/11/2026**.

## 1. Phạm vi và cách đọc

Báo cáo tổng hợp kết quả rà soát trước đó và đối chiếu lại mã nguồn sau khi
tách `mirror_server.py`. Bao gồm backend, giao thức với frontend, giọng nói,
camera, dữ liệu, triển khai và kiểm thử.

- **P1 — Sửa sớm:** sai hành vi, mất kết quả, khó phục hồi hoặc thiếu kiểm soát truy cập.
- **P2 — Cải thiện tiếp:** tăng độ ổn định, khả năng vận hành và chất lượng trải nghiệm.
- **P3 — Hoàn thiện:** giảm chi phí bảo trì và tối ưu sau khi luồng đã ổn định.
- **Đã tái hiện:** có kiểm tra logic độc lập trong đợt phân tích trước; không đồng nghĩa đã thử trên phần cứng.
- **Qua mã nguồn:** thấy nhánh xử lý hoặc thiếu sót trong code; cần bổ sung kiểm thử hồi quy/đầu cuối.
- **Đề xuất:** hạng mục kiến trúc hoặc vận hành, chưa phải lỗi đã quan sát lúc chạy.

**Cập nhật nhóm 5–7 ngày 18/11/2026:** đã triển khai local phần truy cập/bảo mật,
vận hành, giao thức, cấu hình, cache, quan sát và tách trách nhiệm; hồi quy đạt
**153 backend + 46 frontend**, cùng 153 backend đạt trong venv core cài sạch.
Chi tiết và giới hạn: [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md).
BM-25 đã giảm tải bằng code và có harness; **chưa có số đo Pi trước/sau**.
Kiểm thử thiết bị/API thật và CI trên GitHub chưa được ghi nhận là đạt.

**Cập nhật 18/11/2026:** nhóm 4 (BM-11, BM-13, BM-14) đã sửa local, kiểm thử đạt
108 backend + 37 frontend. Xem [báo cáo khép nhánh lỗi và nhạc](2026-11-18-error-paths-and-media-fixes.md).
Nhóm 2/3 đã có [báo cáo điều phối](2026-11-18-orchestration-fixes.md) và
[báo cáo tính đúng đắn](2026-11-18-correctness-fixes.md). BM-17 có cập nhật riêng.
Các mô tả chưa kèm trạng thái cập nhật dưới đây giữ căn cứ của lượt rà soát ban
đầu, không thay cho các báo cáo sửa lỗi. Chưa kiểm chứng đầu cuối thiết bị/API thật.
Bản rà soát ban đầu không sửa code hoặc gọi API; tài liệu không xác minh tình trạng
hiện hành của model/dịch vụ bên ngoài và không chứa khóa API hay nội dung lịch cá nhân.

## 2. Việc đã hoàn thành và giới hạn kiểm chứng

- Đã tách `mirror_server.py` từ 2.436 xuống 82 dòng tại thời điểm refactor.
- Đã phân nhóm controller, transport, service, tiện ích và đường dẫn dùng chung.
- Giữ `MirrorBackend` làm điểm truy cập; các mixin vẫn dùng chung một instance.
- Trong đợt refactor, 9 kiểm thử hồi quy giả lập đã đạt; kiểm tra cú pháp và import entry point đã đạt.
- Việc tách file **không giải quyết** lỗi trạng thái, hủy tác vụ hay nghiệp vụ.
- Lượt yêu cầu “test thử backend” sau đó đã bị ngắt trước khi chạy bộ kiểm thử;
  không ghi nhận lượt đó là một lần kiểm thử thành công mới.
- Nhóm 4 đã sửa local BM-11/BM-13/BM-14, có kiểm thử riêng từng mục trước khi
  chuyển mục; hồi quy cuối đạt 108 backend + 37 frontend. Chi tiết thay đổi,
  cấu hình và giới hạn: [báo cáo nhóm 4](2026-11-18-error-paths-and-media-fixes.md).
- Chưa có kết quả kiểm thử đầu cuối bằng micro/camera/loa hoặc API thật cho danh sách bên dưới.

Tài liệu cấu trúc: [backend/README.md](../../backend/README.md).

## 3. Danh sách ưu tiên

| ID | Ưu tiên | Hạng mục | Căn cứ |
| --- | --- | --- | --- |
| BM-01 | P1 | TTS streaming đảo thứ tự hoặc bỏ câu | Đã tái hiện |
| BM-02 | P1 | Frontend bỏ qua thông báo TTS hoàn tất | Đã tái hiện |
| BM-03 | P1 | Ngắt lời chưa hủy trọn yêu cầu, worker cũ can thiệp phiên mới | Qua mã nguồn |
| BM-04 | P1 | NLU hiểu sai phủ định, mở khóa và ngày tương đối | Đã tái hiện |
| BM-05 | P1 | Lịch lặp, ngày kết thúc và timezone sai | Đã tái hiện một số trường hợp |
| BM-06 | P1 | Vision fallback quay lại yêu cầu camera frontend | Qua mã nguồn |
| BM-07 | P1 | Phiên chụp thiếu trạng thái và xác nhận lưu ảnh | Qua mã nguồn |
| BM-08 | P1 | Dữ liệu mẫu được trình bày như kết quả thật | Qua mã nguồn |
| BM-09 | P1 | Lệnh âm lượng chưa tác động tới âm thanh | Qua mã nguồn |
| BM-10 | P2 | Smart Home mới cập nhật widget, chưa xác nhận thiết bị | Đã sửa local: mô phỏng/adapter có readback; chờ IoT thật |
| BM-11 | P1 | I/O chặn event loop, timeout và fallback thiếu giới hạn chung | Đã sửa local; kiểm thử đạt |
| BM-12 | P2 | Micro/VAD có thể hụt câu và khó ngắt lời trực tiếp | Đã cải thiện local; chờ đo micro/VAD thật |
| BM-13 | P1 | Cache nhạc có thể lưu file thiếu hoặc ghi đè file tạm | Đã sửa local; kiểm thử đạt |
| BM-14 | P2 | Chọn nhạc chưa chính xác, trạng thái phát thiếu xác nhận | Đã sửa local; kiểm thử đạt |
| BM-15 | P1 | Backend LAN và thư viện ảnh thiếu kiểm soát truy cập | Đã sửa local; HTTP/WS security test đạt |
| BM-16 | P1 | Dữ liệu động vào HTML, quyền Electron và TLS quá rộng | Đã sửa local; test markup/quyền/TLS đạt |
| BM-17 | P1 | Bảo toàn source frontend tùy biến | Đã chuẩn bị local; chưa stage/commit/push |
| BM-18 | P1 | Dependencies chưa đủ và chưa có bộ phiên bản tái lập | Core cài sạch và test đạt; chưa cài sạch hardware |
| BM-19 | P2 | Khởi động, hotplug, shutdown và service chưa hoàn thiện | Đã sửa local; chờ boot/hotplug/service thật |
| BM-20 | P2 | Giao thức chưa có schema, mã phiên và snapshot đầy đủ | Đã sửa local; test schema/snapshot/ACK/backpressure đạt |
| BM-21 | P2 | Cấu hình, nguồn dữ liệu và timezone chưa thống nhất | Đã sửa local; test cấu hình/ngày/nguồn dữ liệu đạt |
| BM-22 | P2 | Cache/ảnh thiếu vòng đời; QR còn phụ thuộc mạng ngoài | Đã sửa local; test TTL/quota/QR/low disk đạt |
| BM-23 | P2 | Đo độ trễ chưa bao phủ toàn trình và thiếu thông tin lỗi | Đã bổ sung trace/capability/test; chưa đo Pi |
| BM-24 | P2 | Kiểm thử chưa bao phủ lỗi, đồng thời, offline và phần cứng | 153 backend + 46 frontend đạt local; CI remote chưa chạy |
| BM-25 | P3 | Hiệu ứng giao diện cần đo tải trên Pi | Đã giảm tải/test/harness; chờ đo Pi trước/sau |
| BM-26 | P3 | Tiếp tục tách trách nhiệm sau bước chia file | Đã tách dispatcher/state/adapter/template và inject; hồi quy đạt |

## 4. Chi tiết và tiêu chí nghiệm thu

### BM-01 — TTS streaming đảo thứ tự hoặc kết thúc sớm

- **Vị trí:** [tts_service.py](../../backend/voice/tts_service.py), `feed_sentence()`, `finish_streaming()`.
- **Hiện trạng:** mỗi câu có thread tạo audio riêng; queue nhận theo thứ tự hoàn tất. Tín hiệu kết thúc được đưa vào trước khi tất cả thread tạo audio hoàn thành.
- **Tái hiện trước đó:** đầu vào A → B → kết thúc có thể thành B → kết thúc → A. Player thoát trước khi nhận A.
- **Hướng xử lý:** đánh số câu, giới hạn số tác vụ tổng hợp đồng thời, phát đúng thứ tự; chỉ kết thúc sau khi các câu đã hoàn tất hoặc thất bại có kiểm soát.
- **Nghiệm thu:** cố tình làm chậm A hơn B vẫn đọc A rồi B; không mất câu cuối; xử lý đúng lỗi tổng hợp và lệnh dừng.

### BM-02 — Sự kiện TTS hoàn tất bị bỏ qua

- **Vị trí:** [state_controller.py](../../backend/controllers/state_controller.py), `_handle_tts_finished()`; [SocketClient.js](../../frontend/modules/MMM-StateControl/js/core/SocketClient.js).
- **Hiện trạng:** backend gửi `{"subState":"idle"}`, frontend chỉ điều phối gói có action/state/amplitude. Gói chỉ chứa `subState` không đến callback trạng thái.
- **Tác động:** UI phụ thuộc timer, có thể báo đang nói sau khi loa dừng hoặc trở về idle quá sớm; nếu bật tự tiếp tục nhạc, nhạc có thể trở lại trước khi TTS xong.
- **Hướng xử lý:** thống nhất sự kiện bắt đầu/kết thúc/lỗi TTS; tách thời gian giữ popup khỏi trạng thái phát âm thanh.
- **Nghiệm thu:** thử câu ngắn, câu dài, TTS lỗi và TTS bị ngắt; trạng thái UI phản ánh đúng thời điểm kết thúc, không dựa vào timer cố định.

### BM-03 — Hủy tác vụ chưa bao phủ toàn bộ phiên

- **Vị trí:** [conversation_controller.py](../../backend/controllers/conversation_controller.py), [state_controller.py](../../backend/controllers/state_controller.py), [tts_service.py](../../backend/voice/tts_service.py).
- **Hiện trạng:** dừng loa chưa hủy producer sinh truyện/request đang chạy. Nhiều worker TTS dùng chung stop event, queue và tham chiếu process.
- **Tác động:** yêu cầu A hoàn tất muộn có thể ghi đè B; cleanup của worker cũ có thể mở mic hoặc thay đổi trạng thái phiên mới.
- **Hướng xử lý:** cấp `request_id` và tín hiệu hủy theo phiên; loại kết quả phiên cũ; cleanup theo tài nguyên của từng phiên; giới hạn hàng đợi.
- **Nghiệm thu:** phát A, ngắt, yêu cầu B trong lúc A còn xử lý; không có chunk, âm thanh hoặc cập nhật muộn từ A ảnh hưởng B.

### BM-04 — Fast-path NLU sai ý định và thiếu kiểm tra đầu ra

- **Vị trí:** [gemini_router.py](../../backend/ai/gemini_router.py), `process_user_input()` và các hàm gọi provider; [conversation_controller.py](../../backend/controllers/conversation_controller.py).
- **Đã tái hiện:** “đừng bật đèn phòng khách” → ON; “mở khóa cửa” → LOCKED; “thời gian học ngày mai” → GET_TIME; “ngày mai thứ mấy” → ngày hôm nay; “du lịch Đà Nẵng” → GET_CALENDAR.
- **Nguyên nhân:** khớp chuỗi con rộng, thiếu xử lý phủ định/slot thời gian/động từ đối nghịch; fast-path trả ngay trước khi AI xem xét lại. JSON từ model chưa có schema nghiệp vụ đầy đủ.
- **Hướng xử lý:** luật chính xác cho mẫu rõ ràng; chuyển mẫu mơ hồ sang AI; kiểm tra action, kiểu dữ liệu, slot bắt buộc; bổ sung ngữ cảnh cho “bài khác”, “ngày mai thì sao”.
- **Nghiệm thu:** có bộ câu khẳng định/phủ định/gần giống, kiểm tra cả action lẫn tham số; JSON sai phải bị từ chối hoặc fallback có kiểm soát.

### BM-05 — Parser lịch chưa bảo đảm tính đúng đắn

- **Vị trí:** [calendar_service.py](../../backend/services/calendar_service.py).
- **Đã tái hiện:** tuần nghỉ của `INTERVAL=2` vẫn trả sự kiện; `COUNT=1` vẫn lặp; sự kiện cả ngày tính cả ngày kết thúc; UTC `Z` bị xóa thay vì chuyển timezone; “thứ sáu tuần sau” có thể trả thứ sáu tuần này.
- **Thiếu sót khác:** chưa xử lý đầy đủ EXDATE, RECURRENCE-ID, lần lặp bị sửa/hủy và INTERVAL theo tháng.
- **Hướng xử lý:** parser iCalendar có hỗ trợ recurrence/timezone đầy đủ; xử lý ngày kết thúc theo loại sự kiện; thống nhất diễn giải ngày tương đối.
- **Nghiệm thu:** fixture gồm lịch cách tuần, COUNT, ngoại lệ, UTC/TZID, all-day, sự kiện qua đêm và câu hỏi tuần sau. Mất mạng phải phân biệt cache cũ với không có lịch.

### BM-06 — Vision fallback chưa chuyển hẳn sang OpenCV

- **Vị trí:** [photo_service.py](../../backend/services/photo_service.py), `search_camera_vision()`; [websocket_server.py](../../backend/transport/websocket_server.py); [MMM-StateControl.js](../../frontend/modules/MMM-StateControl/MMM-StateControl.js).
- **Hiện trạng:** frontend không có frame gửi `TRIGGER_BACKEND_VISION`; backend gọi lại hàm gửi yêu cầu mở camera frontend. OpenCV chỉ được dùng trong nhánh không có client.
- **Tác động:** client còn kết nối nhưng WebRTC lỗi có thể lặp quá trình mở/quét camera.
- **Hướng xử lý:** handler dự phòng thực hiện chụp OpenCV trực tiếp; có timeout và giới hạn số lần fallback.
- **Nghiệm thu:** khóa quyền WebRTC trong khi client vẫn kết nối; phải nhận kết quả OpenCV hoặc một lỗi rõ ràng, không lặp.

### BM-07 — Chụp ảnh thiếu vòng đời và xác nhận

- **Vị trí:** [photo_service.py](../../backend/services/photo_service.py), [websocket_server.py](../../backend/transport/websocket_server.py), [CameraManager.js](../../frontend/modules/MMM-StateControl/js/camera/CameraManager.js), [MMM-StateControl.js](../../frontend/modules/MMM-StateControl/MMM-StateControl.js).
- **Hiện trạng:** `startPreview()` có thể trả true dù không lấy được stream; backend tắt `photo_mode_active` ngay khi đếm ngược; một số nhánh cancel sau đó bị bỏ qua. Frontend báo thành công trước xác nhận lưu từ backend.
- **Rủi ro:** tên file chỉ chính xác đến giây có thể trùng; broadcast tới nhiều màn hình có thể kích hoạt nhiều lần chụp; mất kết nối khiến UI và backend lệch phiên.
- **Hướng xử lý:** trạng thái opening/previewing/counting_down/capturing/saving/completed/failed/cancelled; mã phiên, ID ảnh duy nhất, client chịu trách nhiệm và xác nhận lưu.
- **Nghiệm thu:** hủy ở từng giai đoạn, chụp liên tiếp, hai client, lỗi ghi đĩa và mất kết nối đều có kết quả nhất quán.

### BM-08 — Fallback trình bày dữ liệu mẫu như dữ liệu thật

- **Vị trí:** [weather_service.py](../../backend/services/weather_service.py), [gemini_router.py](../../backend/ai/gemini_router.py), [photo_service.py](../../backend/services/photo_service.py), [websocket_server.py](../../backend/transport/websocket_server.py).
- **Hiện trạng:** lỗi thời tiết có thể trả khoảng 27°C; Vision thiếu kết quả có thể trả nhãn và phần trăm tin cậy cố định. Tìm ảnh thất bại có thể dùng một ảnh cố định không đúng chủ đề.
- **Tác động:** người dùng tưởng đã có dữ liệu thật; không phân biệt API lỗi, dữ liệu cũ và không có kết quả. Phần trăm do LLM sinh cũng chưa phải độ tin cậy đã được hiệu chuẩn.
- **Hướng xử lý:** trả trạng thái unavailable/stale/simulated rõ ràng, timestamp/nguồn dữ liệu; fallback ảnh phải ghi nhận là minh họa hoặc báo không tìm thấy.
- **Nghiệm thu:** ngắt mạng hoặc mock API lỗi; không phát biểu nhiệt độ/nhãn giả như kết quả quan sát thật.

### BM-09 — Lệnh âm lượng chưa được thực thi

- **Vị trí:** [conversation_controller.py](../../backend/controllers/conversation_controller.py), nhánh SYSTEM; [gemini_router.py](../../backend/ai/gemini_router.py).
- **Hiện trạng:** router trả `volume`, nhưng handler chỉ xử lý state hoặc đọc response. Việc hiển thị amplitude trên UI không tương đương thay đổi âm lượng loa.
- **Hướng xử lý:** xác định phạm vi âm lượng hệ thống/TTS/nhạc, thực thi qua adapter phù hợp và chỉ xác nhận khi thành công.
- **Nghiệm thu:** tăng/giảm làm thay đổi mức âm lượng đích; lỗi mixer/player không được trả “đã thay đổi”.

### BM-10 — Smart Home chưa có kết nối thiết bị thực

- **Trạng thái 18/11/2026:** Đã sửa local: mô phỏng/adapter có readback; chờ IoT thật. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [state_controller.py](../../backend/controllers/state_controller.py), `update_smart_home()`.
- **Trước đợt sửa này:** cập nhật widget, chưa thấy lớp gửi lệnh và nhận trạng thái thiết bị thực tế. NLU có thể sinh câu “đã bật/khóa” trước khi thực thi.
- **Hướng xử lý:** quyết định rõ chế độ mô phỏng hay tích hợp thiết bị; thêm adapter và xác nhận trạng thái nếu tích hợp thật.
- **Nghiệm thu:** mô phỏng được ghi rõ; chế độ thật phản ánh cả thành công, timeout và thất bại, không chỉ trạng thái mong muốn.

### BM-11 — I/O đồng bộ và chuỗi fallback gây treo/chậm

- **Trạng thái 18/11/2026:** đã sửa local; kiểm thử riêng và hồi quy đạt, chưa thử thiết bị/API thật. Có deadline/ngân sách con, worker giới hạn, native timeout, circuit breaker và thông báo lỗi/hủy theo phiên; SDK đang chạy được loại kết quả muộn. Xem [báo cáo nhóm 4](2026-11-18-error-paths-and-media-fixes.md).
- **Vị trí:** [image_search_service.py](../../backend/services/image_search_service.py), `enrich_entity_knowledge()`; [calendar_service.py](../../backend/services/calendar_service.py); [display_manager.py](../../backend/hardware/display_manager.py); các engine STT/TTS/AI.
- **Trước khi sửa:** hàm async vẫn gọi SDK đồng bộ; singleton lịch lần đầu có thể tải mạng trên event loop; lệnh DPMS chạy đồng bộ. Google Speech/gTTS chưa có timeout cấu hình rõ; thử nhiều provider/model nối tiếp chưa có ngân sách thời gian chung.
- **Hướng xử lý:** I/O async hoặc worker; deadline toàn yêu cầu và timeout từng bước; quản lý lỗi theo loại, giới hạn retry, tạm bỏ provider đang lỗi; hủy/loại kết quả muộn.
- **Nghiệm thu:** giả lập mạng chậm/API lỗi; WebSocket và ngắt lời vẫn phản hồi; toàn yêu cầu kết thúc trong deadline được định nghĩa.

### BM-12 — Thu âm, VAD và ngắt lời còn hạn chế

- **Trạng thái 18/11/2026:** Đã cải thiện local; chờ đo micro/VAD thật. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [audio_recorder.py](../../backend/voice/audio_recorder.py), [microphone_controller.py](../../backend/controllers/microphone_controller.py), [state_controller.py](../../backend/controllers/state_controller.py).
- **Trước đợt sửa này:** bỏ qua khoảng 0,65s sau wakeword; reset nghe ở nhiều tầng; `timeout_sec` không được lưu để VAD dùng mà vẫn hardcode 7s; giới hạn câu 6s. Callback xử lý cả inference, log và signal processing.
- **Hạn chế:** khi TTS đang phát, nhánh muted vẫn dò wakeword nhưng không chạy VAD/STT; nói trực tiếp “dừng” chưa đi vào luồng nhận lệnh. VAD đang dựa RMS, chưa dùng Silero như một số mô tả. Với block 1.280 mẫu/16kHz, callback mic cách nhau khoảng 80ms, không bảo đảm mức phát amplitude 45ms như tài liệu.
- **Hướng xử lý:** buffer có giới hạn và worker xử lý; thống nhất cửa sổ nghe; hiệu chỉnh preroll/guard/VAD bằng bản ghi thực tế. Chọn rõ chiến lược ngắt lời và chống vọng.
- **Nghiệm thu:** nói sát wakeword, câu ngắn/dài, giọng nhỏ, nhạc nền và TTS; đo tỷ lệ hụt câu, kích hoạt nhầm và mất khung trên phần cứng.

### BM-13 — Streaming/cache nhạc có thể lưu file không hoàn chỉnh

- **Trạng thái 18/11/2026:** đã sửa local; kiểm thử riêng và hồi quy đạt, chưa thử thiết bị/API thật. Cache theo ID nội dung, writer chống tải trùng, file tạm riêng, kiểm tra status/Range/độ dài/hash/decoder và cleanup mọi nhánh. Xem [báo cáo nhóm 4](2026-11-18-error-paths-and-media-fixes.md).
- **Vị trí:** [http_server.py](../../backend/transport/http_server.py), `handle_stream_music()`.
- **Trước khi sửa:** request cùng bài dùng chung file tạm; Range bắt đầu byte 0 có thể chỉ tải một phần nhưng vẫn được nâng thành cache hoàn chỉnh theo ngưỡng kích thước; client ngắt có thể để lại file tạm. Lỗi kết nối upstream sau khi tạo ClientSession có nhánh trả về trước cleanup.
- **Hướng xử lý:** dùng ID nội dung, chống tải trùng; xác minh HTTP status, Content-Range/độ dài và dữ liệu audio; đóng tài nguyên trên mọi nhánh; rename nguyên tử sau khi đủ dữ liệu.
- **Nghiệm thu:** hai request đồng thời, seek/range một phần, upstream 403/404 và client ngắt không tạo cache hỏng hay session còn mở.

### BM-14 — Chọn nhạc và hiển thị trạng thái chưa đáng tin cậy

- **Bổ sung lỗi B Ray:** sửa việc tên kênh phát hành (EvB Records) ghi đè
  nghệ sĩ tách từ tiêu đề; truy vấn thực `bray` đã lấy được nguồn audio.
  Hồi quy hiện đạt 176 ca backend. Xem [báo cáo B Ray/kênh phát hành](2026-11-18-bray-publisher-metadata-fix.md).
- **Cập nhật theo yêu cầu tìm dễ hơn:** đã thêm xếp hạng tên rút gọn/lỗi gõ nhẹ,
  tên nghệ sĩ ngắn/hát chung, local thiếu nghệ sĩ có thông báo rõ; tìm metadata
  10 kết quả trước khi lấy một URL audio. Hồi quy backend hiện đạt 172 ca.
  Xem [báo cáo tìm nhạc linh hoạt](2026-11-18-flexible-music-search.md).
- **Bổ sung 18/11/2026:** sửa alias MTP/M-TP/M.T.P và tiêu đề YouTube nhiều phần
  có nhãn OFFICIAL; đã chọn được nguồn audio thực cho “Nơi này có anh của Sơn
  Tùng MTP”. Hồi quy backend hiện đạt 158 ca. Xem [báo cáo sửa tìm nhạc MTP](2026-11-18-music-mtp-lookup-fix.md).

- **Trạng thái 18/11/2026:** đã sửa local; kiểm thử riêng và hồi quy đạt, chưa thử thiết bị/API thật. Khớp title/artist riêng, metadata từ nguồn thực, URL public cấu hình được, playback_id và trạng thái theo sự kiện Audio/feedback. Xem [báo cáo nhóm 4](2026-11-18-error-paths-and-media-fixes.md).
- **Vị trí:** [media_service.py](../../backend/services/media_service.py), [MediaPlayerWidget.js](../../frontend/modules/MMM-StateControl/js/components/MediaPlayerWidget.js).
- **Trước khi sửa:** mức khớp 50% token có thể chọn nhầm bài; tiêu đề trả về có thể theo yêu cầu thay vì file thực. Trường rỗng bị thay bằng “Bài hát”/“Ca sĩ” có thể làm mất ý định chỉ tìm theo nghệ sĩ. URL proxy hardcode localhost; UI chuyển “đang phát” trước khi audio phát thành công.
- **Hướng xử lý:** metadata nhất quán, điểm khớp có tên bài/nghệ sĩ; giữ khác biệt giữa rỗng và placeholder; URL theo cấu hình; trạng thái dựa vào sự kiện player và phản hồi lỗi về backend.
- **Nghiệm thu:** bài gần tên nhau, yêu cầu chỉ ca sĩ, bài không tồn tại, player lỗi và màn hình ở máy khác đều cho kết quả rõ ràng.

### BM-15 — Kiểm soát truy cập backend/ảnh còn thiếu

- **Trạng thái 18/11/2026:** Đã sửa local; HTTP/WS security test đạt. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [mirror_server.py](../../backend/mirror_server.py), [websocket_server.py](../../backend/transport/websocket_server.py), [http_server.py](../../backend/transport/http_server.py).
- **Trước đợt sửa này:** mặc định bind 0.0.0.0; WebSocket chưa xác thực client/Origin; HTTP có gallery và đường dẫn ảnh, chưa phân quyền. Whitelist cổng 8080 của MagicMirror không bảo vệ dịch vụ Python.
- **Hướng xử lý:** tách giao tiếp điều khiển local khỏi chia sẻ ảnh LAN; xác thực/Origin theo chức năng, link ảnh có phạm vi/thời hạn nếu cần; kiểm tra schema, loại ảnh và kích thước sau giải mã. Cấu hình giới hạn kết nối/tần suất phù hợp.
- **Nghiệm thu:** client không được phép không gọi được chức năng và không xem toàn bộ gallery; ảnh/payload sai bị từ chối có thông báo. Kiểm tra trong mạng thử nghiệm được kiểm soát.

### BM-16 — HTML động, quyền Electron và TLS

- **Trạng thái 18/11/2026:** Đã sửa local; test markup/quyền/TLS đạt. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [KnowledgeCard.js](../../frontend/modules/MMM-StateControl/js/components/KnowledgeCard.js), [VisionPopup.js](../../frontend/modules/MMM-StateControl/js/components/VisionPopup.js), [electron.js](../../frontend/js/electron.js), [image_search_service.py](../../backend/services/image_search_service.py).
- **Trước đợt sửa này:** dữ liệu AI được chèn vào innerHTML; Electron tự cấp quyền và chấp nhận lỗi chứng chỉ rộng; tìm ảnh có nhánh tắt xác minh TLS.
- **Hướng xử lý:** dùng textContent cho dữ liệu, sanitize khi thật sự cần HTML; quyền theo origin/chức năng; xác minh chứng chỉ và xử lý lỗi kết nối đúng cách.
- **Nghiệm thu:** chuỗi chứa markup được hiển thị như văn bản; origin ngoài không được cấp camera; chứng chỉ không hợp lệ bị từ chối theo cấu hình.

### BM-17 — Source frontend tùy biến chưa nằm trong Git

- **Cập nhật 18/11/2026:** đã sửa ignore để nhận source module và cấu hình mẫu, bổ sung mẫu env và công cụ xuất source. Chưa stage/commit/push hoặc đổi remote. Xem [báo cáo bảo toàn source và thư mục](2026-11-18-source-preservation-and-folders.md). GitHub chưa lưu các thay đổi này; dữ liệu runtime đã tracked trước đó vẫn ở index/lịch sử cũ, được lọc khi xuất gói mới.
- **Vị trí:** [.gitignore](../../.gitignore), `modules/MMM-StateControl/`.
- **Đã kiểm tra:** `/modules/*` đang bỏ qua module; `git ls-files modules/MMM-StateControl` không trả file.
- **Hướng xử lý:** theo dõi source module, tiếp tục bỏ qua nhạc/cache hoặc có cơ chế đóng gói riêng; giữ cấu hình mẫu có thể dựng giao diện thực tế.
- **Nghiệm thu:** clone sạch có đủ code giao diện tùy biến; không cần lấy thủ công từ máy đang chạy.

### BM-18 — Cài đặt chưa tái lập đầy đủ

- **Trạng thái 18/11/2026:** Core cài sạch và test đạt; chưa cài sạch hardware. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [requirements.txt](../../backend/requirements/requirements.txt), [models/README.md](../../backend/models/README.md), [cách cài đặt và sử dụng](../../README.md#cài-đặt-và-sử-dụng).
- **Trước đợt sửa này:** chưa khai báo trực tiếp aiohttp, gTTS, requests, scipy, qrcode; một số là optional nhưng ảnh hưởng chức năng. Chủ yếu dùng cận dưới phiên bản. Thiếu kiểm tra công cụ hệ thống như player, ffmpeg và lệnh điều khiển màn hình.
- **Hướng xử lý:** phân nhóm core/optional, khóa bộ phiên bản đã kiểm chứng; preflight dependency/model/công cụ; quy trình cài đặt và xác minh model rõ ràng.
- **Nghiệm thu:** cài trên môi trường sạch từ tài liệu; các capability sẵn sàng/không sẵn sàng được báo chính xác. Kiểm tra lại qrcode trước khi khẳng định QR offline hoạt động.

### BM-19 — Quản lý vòng đời và tự phục hồi

- **Trạng thái 18/11/2026:** Đã sửa local; chờ boot/hotplug/service thật. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [run_backend.sh](../../run_backend.sh), [app_main.py](../../backend/app_main.py), [audio_recorder.py](../../backend/voice/audio_recorder.py), [cách cài đặt và sử dụng](../../README.md#cài-đặt-và-sử-dụng).
- **Trước đợt sửa này:** script dùng `fuser -k 8085/tcp`; deploy chỉ có README trong khi mô tả nhiều service/script. Micro mở thất bại chưa có vòng reconnect. Shutdown chưa thu gom đầy đủ TTS, worker và tác vụ; console readline chạy trong executor cần kiểm tra khi dừng.
- **Hướng xử lý:** quản lý đúng tiến trình/service, không giết tiến trình bất kỳ giữ cổng; retry phần cứng có backoff; shutdown tuần tự có deadline và theo dõi tác vụ.
- **Nghiệm thu:** bật máy tự chạy, rút/cắm lại mic, cổng bận, SIGTERM và khởi động lại không để process/player hoặc thiết bị còn giữ.

### BM-20 — Giao thức và khôi phục kết nối chưa đầy đủ

- **Trạng thái 18/11/2026:** Đã sửa local; test schema/snapshot/ACK/backpressure đạt. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [websocket_server.py](../../backend/transport/websocket_server.py), [state_controller.py](../../backend/controllers/state_controller.py), [SocketClient.js](../../frontend/modules/MMM-StateControl/js/core/SocketClient.js).
- **Trước đợt sửa này:** state/subState/action chưa thành schema thống nhất, chưa có request ID/phiên bản/ack; reconnect chỉ gửi state và subState. Broadcast gửi tuần tự, một client chậm có thể ảnh hưởng các client khác. Chưa có snapshot media/photo/job đang chạy.
- **Hướng xử lý:** định nghĩa envelope/schema, nguồn trạng thái chính và quy tắc chuyển; ack cho tác vụ cần xác nhận; snapshot đủ khi reconnect; chính sách backpressure và loại amplitude cũ.
- **Nghiệm thu:** reconnect giữa lúc chụp/phát nhạc/đọc truyện; UI phục hồi đúng hoặc hủy phiên rõ ràng, client chậm không làm nghẽn điều khiển.

### BM-21 — Cấu hình, timezone và nguồn dữ liệu phân tán

- **Trạng thái 18/11/2026:** Đã sửa local; test cấu hình/ngày/nguồn dữ liệu đạt. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [gemini_router.py](../../backend/ai/gemini_router.py), [calendar_service.py](../../backend/services/calendar_service.py), [weather_service.py](../../backend/services/weather_service.py), [config.js](../../frontend/config/config.js), [app_main.py](../../backend/app_main.py).
- **Trước đợt sửa này:** đọc env tại nhiều nơi; riêng `_load_env_file()` trong router tìm ở backend/.env thay vì .env gốc. Nhiều nơi dùng giờ hệ điều hành nhưng mô tả GMT+7. Ngày lễ âm hardcode 2025–2030; lịch cá nhân hardcode khác lịch ngày lễ UI. City mặc định từ fast-path có thể làm mất địa điểm chưa nằm trong danh sách.
- **Hướng xử lý:** cấu hình tập trung và kiểm tra lúc khởi động; timezone-aware; nguồn lịch/thời tiết nhất quán; nhận diện ngày/vị trí trước khi tạo lời đáp; báo giới hạn năm ngày lễ thay vì đoán.
- **Nghiệm thu:** chạy với timezone hệ điều hành khác, thành phố ngoài danh sách, đổi lịch qua cấu hình và hỏi ngày lễ ngoài khoảng hỗ trợ.

### BM-22 — Vòng đời cache/ảnh và QR offline

- **Trạng thái 18/11/2026:** Đã sửa local; test TTL/quota/QR/low disk đạt. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [tts_service.py](../../backend/voice/tts_service.py), [media_service.py](../../backend/services/media_service.py), [photo_service.py](../../backend/services/photo_service.py), [PhotoPreview.js](../../frontend/modules/MMM-StateControl/js/components/PhotoPreview.js).
- **Trước đợt sửa này:** chưa có quota/TTL/dọn file tạm cho TTS, nhạc và ảnh; cache TTS cùng câu có thể dùng chung tên file tạm. Frontend tạo QR qua dịch vụ ngoài dù backend có nhánh tạo QR local.
- **Hướng xử lý:** dung lượng tối đa, chính sách giữ/xóa và dọn file dang dở; khóa theo cache key hoặc file tạm riêng; tạo và sử dụng QR local, tránh phụ thuộc Internet cho chia sẻ LAN.
- **Nghiệm thu:** cache vượt quota được xử lý; hai tác vụ cùng câu không làm hỏng file; điện thoại cùng LAN xem QR/ảnh khi Internet ngắt. TTS chưa cache phải báo đúng khả năng offline.

### BM-23 — Chỉ số hiệu năng và báo lỗi chưa đầy đủ

- **Trạng thái 18/11/2026:** Đã bổ sung trace/capability/test; chưa đo Pi. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [conversation_controller.py](../../backend/controllers/conversation_controller.py), [stt_service.py](../../backend/voice/stt_service.py), các transport/engine.
- **Trước đợt sửa này:** tổng thời gian đang là STT + NLU, chưa gồm VAD, thực thi chức năng và TTS; fallback local có thể bỏ thời gian chờ cloud trong latency trả về. Nhiều except bỏ qua lỗi; readiness đôi khi chỉ dựa trên việc tạo client hoặc đặt is_ready=True.
- **Hướng xử lý:** trace theo request ID; đo wakeword, endpoint, STT, NLU, action, audio đầu tiên và hoàn tất; p50/p95, tỷ lệ lỗi/fallback, CPU/RAM; capability theo kiểm tra thực tế. Log lỗi đủ ngữ cảnh, không ghi khóa/API payload nhạy cảm.
- **Nghiệm thu:** một yêu cầu chậm chỉ ra được chậm ở bước nào; provider timeout được tính vào tổng; startup không khẳng định API hoạt động chỉ vì đã tạo client.

### BM-24 — Kiểm thử và tài liệu chưa phản ánh đủ hành vi

- **Trạng thái 18/11/2026:** 153 backend + 46 frontend đạt local; CI remote chưa chạy. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [test/](../manual/), [test/backend/test_backend_structure.py](../backend/test_backend_structure.py), [README dự án](../../README.md), [hướng dẫn kiểm thử](../README.md).
- **Trước đợt sửa này:** 9 test mới bảo vệ việc tách file, chưa chứng minh toàn hệ thống đúng. Các script phần cứng chủ yếu tương tác/in kết quả; chưa có CI trong workspace. Tài liệu có khẳng định tốc độ, độ chính xác/offline và chức năng hoàn thiện cần đối chiếu lại với code/phép đo.
- **Hướng xử lý:** test regression cho BM-01…BM-23, fixture offline, timeout/concurrency/reconnect; test frontend-backend contract; quy trình đầu cuối phần cứng riêng. Mỗi lỗi sửa phải có tiêu chí pass/fail, sau đó cập nhật tài liệu theo kết quả thực.
- **Nghiệm thu:** kiểm thử tự động không phụ thuộc API/phần cứng chạy được trong CI; có biên bản kiểm thử thực tế và phân biệt kết quả đo với mục tiêu.

### BM-25 — Đo và giảm tải render trên thiết bị đích

- **Trạng thái 18/11/2026:** Đã giảm tải/test/harness; chờ đo Pi trước/sau. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [SiriWaveVisualizer.js](../../frontend/modules/MMM-StateControl/js/audio/SiriWaveVisualizer.js), [css/](../../frontend/modules/MMM-StateControl/css/), [electron.js](../../frontend/js/electron.js).
- **Trước đợt sửa này:** canvas vẽ liên tục ở trạng thái active, nhiều blur/glow/animation; Electron mặc định tắt tăng tốc phần cứng nếu không có cấu hình bật. Chưa đo để kết luận đây là nút thắt thực tế trên Pi.
- **Hướng xử lý:** profile FPS/CPU/nhiệt, dừng hoặc giảm tần suất khi không cần; điều chỉnh hiệu ứng và GPU theo kết quả đo.
- **Nghiệm thu:** so sánh trước/sau trên cùng thiết bị, duy trì trải nghiệm mà không gây mất khung âm thanh hoặc tăng độ trễ điều khiển.

### BM-26 — Tiếp tục tách trách nhiệm sau khi chia file

- **Trạng thái 18/11/2026:** Đã tách dispatcher/state/adapter/template và inject; hồi quy đạt. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md) để biết cấu hình, kiểm thử và giới hạn.

- **Vị trí:** [mirror_server.py](../../backend/mirror_server.py), [controllers/](../../backend/controllers/), [http_server.py](../../backend/transport/http_server.py), [gemini_router.py](../../backend/ai/gemini_router.py).
- **Trước đợt sửa này:** mixin vẫn phụ thuộc state/phương thức trên cùng instance; router còn lớn; controller hội thoại vừa định tuyến vừa thực thi action; HTTP còn chứa HTML và logic proxy.
- **Hướng xử lý:** sau khi có test bảo vệ, tách action dispatcher, state/session owner và adapter theo interface; chuyển template HTML ra riêng khi cần; giảm phụ thuộc chéo. Chưa cần microservices.
- **Nghiệm thu:** có thể kiểm thử một chức năng bằng dependency rõ ràng; mỗi trạng thái có một nơi chịu trách nhiệm; thay đổi cấu trúc và thay đổi hành vi được review riêng.

## 5. Thứ tự triển khai đề xuất

1. **Bảo toàn source:** BM-17; xác lập môi trường cài đặt BM-18 và baseline kiểm thử BM-24.
2. **Sửa lỗi điều phối:** BM-01, BM-02, BM-03; gắn mã phiên tối thiểu của BM-20 để chống kết quả muộn.
3. **Sửa tính đúng đắn:** BM-04, BM-05, BM-06, BM-07, BM-08, BM-09.
4. **Khép các nhánh lỗi — đã sửa local, kiểm thử đạt:** BM-11, BM-13, BM-14;
   đã kiểm thử riêng trước khi chuyển mục, hồi quy cuối 108 backend + 37 frontend.
   Xem [báo cáo nhóm 4](2026-11-18-error-paths-and-media-fixes.md); chưa thử thiết bị/API thật.
5. **Kiểm soát truy cập — đã sửa local:** BM-15, BM-16; kiểm thử HTTP/WS, markup, quyền và TLS đạt; chờ Electron/mạng triển khai thật.
6. **Vận hành và trải nghiệm — đã triển khai local:** BM-10, BM-12, BM-19, BM-20, BM-21, BM-22, BM-23; còn nghiệm thu phần cứng/API/LAN thực tế.
7. **Tối ưu/bảo trì — đã triển khai code và kiểm thử:** BM-25, BM-26; cập nhật tài liệu/CI BM-24, core sạch BM-18. BM-25 chờ đo Pi trước/sau; chưa chạy CI remote. Xem [báo cáo nhóm 5–7](2026-11-18-security-operations-and-maintenance.md).

Khi xử lý, cập nhật trạng thái từng ID, mô tả thay đổi, lệnh kiểm thử, kết quả
và giới hạn còn lại. Không đánh dấu hoàn tất chỉ vì đã di chuyển hàm sang file khác.
