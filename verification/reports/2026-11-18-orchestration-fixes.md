# Sửa nhóm 2 — Điều phối hội thoại và TTS

Ngày thực hiện: **18/11/2026**.

## 1. Phạm vi và kết quả

Đã sửa local **BM-01, BM-02, BM-03** và bổ sung mã yêu cầu/mã lượt nói tối
thiểu thuộc **BM-20**. Đã đạt **32 kiểm thử backend + 14 kiểm thử frontend**,
không dùng API AI/TTS hoặc thiết bị thật trong các ca kiểm thử.

Chưa kiểm chứng đầu cuối bằng micro/camera/loa thật. Chưa sửa các nhóm triển
khai 3, 4, 5 hoặc đánh dấu hoàn thành toàn bộ BM-20. Chưa commit/push hay khởi
động lại ứng dụng đang chạy.

## 2. BM-01 — Giữ thứ tự câu và chờ phát hết

File chính: [tts_service.py](../../backend/voice/tts_service.py).

- Mỗi lượt nói có `SpeechSession` riêng: tín hiệu dừng, kết quả tổng hợp,
  bộ đếm câu, cờ kết thúc, process player và callback.
- Đánh số câu **trước khi tổng hợp**; player chờ kết quả theo số câu. Câu B tạo
  audio xong trước A vẫn phải chờ A phát xong.
- `finish_streaming()` đóng đầu vào. Player chỉ hoàn tất khi đã xử lý hết số
  câu được nhận, thay vì nhận sentinel trước các worker còn đang tổng hợp.
- Hai worker tổng hợp dùng chung trong một `TTSService`; không tạo một thread
  cho mỗi câu. Queue công việc tối đa 8; mỗi phiên có tối đa 8 câu chờ xử lý,
  ngoài câu đang phát. Khi đầy, producer chờ; lời gọi từ controller dùng
  `asyncio.to_thread()` để event loop tiếp tục nhận ngắt lời.
- Câu tổng hợp lỗi được ghi nhận và bỏ qua có kiểm soát; những câu sau vẫn
  được phát, kết quả cuối là lỗi. Lỗi player cũng có kết quả cuối rõ ràng.
- `speak()` và streaming dùng chung pipeline. Giữ tham số `wait`, `on_finish`
  và cách gọi feed/finish cũ; controller dùng session handle tường minh.
- File tạm tổng hợp có tên riêng cho mỗi lần tạo, tránh worker cũ và mới
  ghi/xóa cùng file `.tmp`. Đây là cô lập tài nguyên phục vụ nhóm điều phối;
  quota/TTL cache của BM-22 vẫn chưa triển khai.

## 3. BM-02 — Trạng thái âm thanh độc lập với popup

File chính: [state_controller.py](../../backend/controllers/state_controller.py),
[SocketClient.js](../../frontend/modules/MMM-StateControl/js/core/SocketClient.js),
[MMM-StateControl.js](../../frontend/modules/MMM-StateControl/MMM-StateControl.js).

| Sự kiện | Ý nghĩa |
| --- | --- |
| `TTS_STARTED` | Bắt đầu lượt xử lý/phát TTS; có `speech_id`, `state`, `subState` |
| `TTS_FINISHED` | Player đã xử lý hết câu; `status=finished`, hoặc `skipped` khi tắt/thiếu TTS/player |
| `TTS_ERROR` | Tổng hợp/player/khởi tạo TTS lỗi; UI kết thúc trạng thái nói |
| `STOP_SPEAKING` | Backend đã nhận lệnh hủy và dừng lượt hiện tại |
| `STREAM_FINISH` | Producer đã sinh xong văn bản; không đồng nghĩa audio đã phát xong |

- Backend gom các chỗ gọi TTS ở hội thoại, lịch, nhạc và camera qua cùng một
  phương thức phát có sự kiện vòng đời; callback mang mã lượt nói/yêu cầu.
- Frontend nhận cả gói chỉ có `subState`; không biến gói này thành `state=0`.
- Timer popup chỉ ẩn nội dung. Timer và kết thúc stream chữ không đổi trạng
  thái nói, không tự tiếp tục nhạc.
- Frontend dựa vào sự kiện kết thúc/lỗi TTS để trả trạng thái về idle. Khi bật
  `autoResumeMusicAfterVoice`, nhạc được tiếp tục tại sự kiện này, hoặc xác nhận
  ngắt lời từ backend. Click ngắt lời không phát nhạc lại trước xác nhận dừng.
- Sự kiện kết thúc có `speech_id` cũ không được kết thúc lượt nói mới. Snapshot
  reconnect bổ sung `request_id`, `speech_id` bên cạnh state/subState.

`TTS_STARTED` đánh dấu đầu pipeline, bao gồm thời gian chờ tổng hợp; không phải
phép đo thời điểm mẫu audio đầu tiên ra loa. Biên độ vẫn là mô phỏng có sẵn,
chưa phải phân tích waveform của audio.

## 4. BM-03 — Hủy yêu cầu và chặn kết quả muộn

File chính: [request_session.py](../../backend/controllers/request_session.py),
[conversation_controller.py](../../backend/controllers/conversation_controller.py),
[microphone_controller.py](../../backend/controllers/microphone_controller.py),
[websocket_server.py](../../backend/transport/websocket_server.py).

- Mỗi yêu cầu có `request_id`, tín hiệu hủy và task thuộc quyền sở hữu của nó.
  Yêu cầu mới hủy yêu cầu trước; caller console/micro/WebSocket vẫn tồn tại.
- Chặn kết quả NLU cũ trước khi dispatch action, kể cả provider bỏ qua lần
  hủy đầu tiên. Broadcast kiểm tra context của yêu cầu trước khi gửi.
- Ngắt lời hủy cả NLU, consumer truyện, tác vụ camera/Vision đang chờ và TTS.
  Producer truyện kiểm tra tín hiệu hủy trước/sau khi nhận chunk; đóng iterator
  tại chính thread của producer, không đưa chunk/finish cũ vào phiên mới.
- Queue chunk truyện tối đa 8; tối đa 2 producer được vào lời gọi stream SDK
  cùng lúc. Tách đủ các câu trong một chunk, giữ câu ngắn và phần đuôi cuối.
- Cleanup TTS chỉ tác động đến tài nguyên của phiên đó. Worker cũ không được
  dừng player mới, mở mic của phiên mới hoặc gửi biên độ/callback kết thúc muộn.
- Wakeword hủy cả khi đang thinking, rồi chuyển sang nghe; vẫn giữ preview
  camera đang mở. UI/phím tắt cũng cho ngắt khi đang thinking.
- Frontend gửi lại `request_id`; backend từ chối phản hồi/lệnh mang mã cũ.
  Callback camera giữ mã của yêu cầu lúc bắt đầu, không lấy nhầm mã mới khi
  hoàn tất muộn. Đây chưa phải vòng đời phiên chụp đầy đủ của BM-07.
- WebSocket tiếp tục đọc được lệnh dừng trong lúc chờ camera/Vision; mỗi kết
  nối chỉ có một tác vụ camera/Vision nặng đang xử lý. Task này được thu gom
  khi mất kết nối. Thuật toán fallback camera và dữ liệu Vision giữ nguyên.

## 5. Kiểm thử đã chạy

Chạy từ thư mục gốc:

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
node verification/frontend/test_voice_coordination.cjs
node --check frontend/modules/MMM-StateControl/MMM-StateControl.js
node --check frontend/modules/MMM-StateControl/js/core/SocketClient.js
git diff --check
```

| Bộ kiểm thử | Kết quả | Nội dung chính |
| --- | --- | --- |
| `test_backend_structure.py` | 9/9 | Giữ hồi quy cấu trúc; cập nhật kỳ vọng thêm `TTS_STARTED` sau mở preview |
| `test_tts_coordination.py` | 9/9 | A chậm hơn B vẫn đọc A→B→C; không mất câu cuối; lỗi tổng hợp/player; dừng, queue đầy, cleanup cũ |
| `test_request_coordination.py` | 14/14 | NLU muộn, ngắt khi thinking, truyện muộn, câu ngắn/đuôi, callback TTS thật qua event loop; wakeword giữ preview; WebSocket nhận dừng khi Vision đang chờ |
| `test_voice_coordination.cjs` | 14/14 | Dispatch subState/TTS, loại mã cũ, reconnect, câu ngắn/dài, timer không kết thúc audio, lỗi/ngắt, camera trả muộn |
| Kiểm tra cú pháp JS và whitespace | Đạt | Hai file frontend đã sửa; `git diff --check` |

Lượt backend trong sandbox có hiện tượng chờ ở bước shutdown executor của
asyncio, dù future đã hoàn tất. Kết quả 32/32 ở trên được lấy từ lượt chạy ngoài
sandbox đã được cho phép; không tính lượt bị treo là thành công.

## 6. Giới hạn và bước kiểm chứng trên máy chạy

- SDK đồng bộ đang ở giữa lời gọi mạng không thể bị cưỡng bức dừng an toàn từ
  Python thread. Sau hủy, kết quả bị loại; số worker bị giới hạn. Nếu cả hai
  worker mắc kẹt, yêu cầu mới có thể chờ. Deadline/timeout toàn yêu cầu và
  provider thuộc BM-11, chưa được giải quyết trong đợt này.
- Mã yêu cầu là cơ chế điều phối, chưa phải xác thực/quyền truy cập hoặc schema
  giao thức hoàn chỉnh. Client cũ không gửi mã vẫn tương thích nhưng không có
  cùng khả năng chặn phản hồi đầu vào muộn; cần cập nhật backend/frontend cùng nhau.
- Chưa có snapshot media/photo đầy đủ, ack lưu ảnh, sửa fallback OpenCV,
  reconnect micro, shutdown tổng thể hoặc chính sách cache hoàn chỉnh.
- Chưa đo độ trễ/CPU/RAM hoặc nghe thử giọng nói trên Pi; các số kiểm thử không
  chứng minh độ chính xác VAD/STT hay chất lượng âm thanh thực tế.

Sau khi triển khai cả backend và frontend, cần thử câu ngắn, câu dài/truyện,
ngắt A rồi hỏi B, wakeword khi đang thinking/nói, TTS mất mạng/player lỗi và
bật tự tiếp tục nhạc. Quan sát UI đến đúng lúc loa dừng, không có chữ/âm thanh
cũ xuất hiện sau B và mic vẫn nhận lệnh tiếp theo.

## Cập nhật tiếp theo cùng ngày

Nhóm 3 đã tiếp tục sửa BM-04…BM-09, gồm vòng đời/xác nhận lưu ảnh và fallback
Vision nêu là giới hạn ở báo cáo này. Trạng thái mới nhất, giao thức hiện tại
và kết quả 68 backend + 27 frontend nằm trong
[báo cáo tính đúng đắn](2026-11-18-correctness-fixes.md). Các số 32/14 ở trên là
kết quả tại thời điểm hoàn tất riêng nhóm 2.

## Cập nhật nhóm 4

Các giới hạn BM-11/BM-13/BM-14 trong báo cáo này đã được xử lý tiếp ở
[báo cáo khép nhánh lỗi và nhạc](2026-11-18-error-paths-and-media-fixes.md).
Kết quả mới nhất là 108 backend + 37 frontend; các số phía trên là kết quả
của lượt sửa trước, không phải số kiểm thử toàn bộ hiện tại.
