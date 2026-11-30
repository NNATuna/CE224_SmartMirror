# Kết quả kiểm thử giọng nói MagicMirror

**Ngày đo** 26/11/2026, múi giờ Việt Nam. Raspberry Pi 5, Python 3.13.5, commit nền `67cbd41` cùng các thay đổi hiện có trong workspace.

## 1. Tổng hợp

Đã chạy đủ **112 tệp** gồm 56 WAV và 56 MP3 của **39 câu lệnh**, với 20 nhãn giọng. Bỏ qua cặp `25_v2_doan_trang.wav/.mp3` vắng mặt dù có dòng trong danh sách. Mỗi phiên bản định dạng được chạy một lần. WAV và MP3 cùng tên là hai bản mã hóa của cùng mẫu giọng, nên số liệu theo tệp không đại diện cho 112 lần nói độc lập. [Bảng câu gốc](../verification/manual/data_voice_test/danh_sach.csv)

| Tập đo | STT khớp cả câu | Tỷ lệ lỗi token | Đúng action | Đạt chức năng | STT P50 / P95 (n) | NLU P50 / P95 (n) | Tổng P50 / P95 (n) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Tất cả | 66/112 (58.9%) | 69/782 (8.82%) | 103/112 | 92/112 | 662,8 / 1 498,0 (112) | 398,8 / 1 065,3 (103) | 1 160,8 / 5 368,4 (112) |
| Tất cả, STT Zipformer cục bộ | 79/112 (70.5%) | 105/782 (13.43%) | — | — | 95,9 / 186,2 (112) | — | — |
| WAV | 31/56 (55.4%) | 37/391 (9.46%) | 51/56 | 46/56 | 626,9 / 1 566,3 (56) | 397,6 / 2 517,7 (52) | 1 174,8 / 5 625,4 (56) |
| WAV, STT Zipformer cục bộ | 40/56 (71.4%) | 52/391 (13.30%) | — | — | 90,7 / 203,7 (56) | — | — |
| MP3 | 35/56 (62.5%) | 32/391 (8.18%) | 52/56 | 46/56 | 713,7 / 1 482,6 (56) | 411,5 / 923,2 (51) | 1 156,0 / 5 368,4 (56) |
| MP3, STT Zipformer cục bộ | 39/56 (69.6%) | 53/391 (13.55%) | — | — | 102,5 / 186,2 (56) | — | — |

Đối chứng 39 câu gốc nhập thẳng vào backend đạt **37/39** action và **36/39** chức năng. Nguồn STT thực tế trong luồng `auto` — Groq 67 lượt, local 4 lượt, Google 41 lượt.

## 2. Phương pháp và tiêu chí

[Tệp WAV, MP3 và danh sách câu lệnh](../verification/manual/data_voice_test/)

- FFmpeg giải mã từng tệp thành PCM 16 kHz mono trước khi bắt đầu đo. Chạy `HybridSTT` với cấu hình dự án, sau đó đưa transcript qua `MirrorBackend.handle_user_prompt` và nhận sự kiện trên WebSocket loopback. Chạy lại cùng PCM với Zipformer để đối chiếu STT cục bộ.
- Khớp STT so sánh chữ thường sau chuẩn hóa Unicode NFC, bỏ dấu câu và giữ dấu tiếng Việt. Tỷ lệ lỗi token dùng khoảng cách Levenshtein trên token tách theo khoảng trắng, chia tổng token chuẩn. Chữ số và cách đọc số bằng chữ được xem là khác nhau trong phép đo nghiêm ngặt này.
- Mọi độ trễ trong bảng tính bằng ms. STT bắt đầu sau khi đã có PCM. NLU đo lời gọi router. Tác vụ tính từ lúc vào dispatcher đến khi client nhận phản hồi đầu tiên. Tổng tính từ PCM tới sự kiện nghiệp vụ đầu tiên, kể cả sự kiện báo lỗi. Lượt xử lý trực tiếp theo trạng thái camera có thể bỏ qua router và dispatcher. P50 là trung vị, P95 dùng hạng gần nhất, n là số lượt có mốc tương ứng.
- Hỏi giờ, ngày và ngày lễ chấm theo đồng hồ và ngày đo. Các nhóm khác chấm theo nội dung, tham số và sự kiện quan sát được. Với câu “sáng mai” (15), lịch mẫu có cả sự kiện sáng và chiều để kiểm tra bộ lọc. Với câu hỏi mang ô vào tối mai (21), tiêu chí yêu cầu dữ liệu theo buổi tối.
- Lịch sử dụng iCalendar mẫu, làm mới lịch dùng Dashboard mô phỏng. Smart Home, âm lượng và màn hình được kiểm tra ở mức phần mềm. Camera dùng client thử và JPEG hình cốc. Khi chụp, client chờ đếm ngược, gửi JPEG và kiểm tra byte đã lưu. Vision, thời tiết, tìm ảnh và tìm nguồn nhạc dùng luồng tra cứu của dự án. Nhạc được chấm ở mức chọn đúng bài và phát lệnh, còn âm thanh thực tế nằm ngoài phép đo. TTS và giai đoạn nghe qua micro không tham gia phép thử.

Trong đợt đo, log ghi 42 lần lỗi HTTP từ Groq STT và lỗi ở tầng NLU gồm JSONDecodeError (8), ServiceBusy (5), ServerError (1). Các lần gọi lỗi là số sự kiện log, có thể đi kèm một kết quả dự phòng thành công. Phép đối chứng văn bản chạy sau lượt âm thanh và dùng cùng router và dịch vụ, nên chênh lệch cũng có thể chịu ảnh hưởng của trạng thái dịch vụ qua mạng.

## 3. Kết quả theo chức năng

| Chức năng | Số câu | Tệp | STT khớp | Đúng action | Đạt chức năng | Tổng P50 / P95 (n) |
| --- | --- | --- | --- | --- | --- | --- |
| Hỏi đáp | 01–03 | 10 | 10/10 (100.0%) | 10/10 | 10/10 | 1 921,3 / 3 845,7 (10) |
| Giờ | 04–06 | 8 | 6/8 (75.0%) | 8/8 | 8/8 | 955,8 / 1 708,7 (8) |
| Ngày | 07–09 | 8 | 7/8 (87.5%) | 7/8 | 7/8 | 1 048,0 / 3 519,0 (8) |
| Ngày lễ | 10–12 | 8 | 1/8 (12.5%) | 8/8 | 8/8 | 1 219,7 / 3 966,0 (8) |
| Xem lịch | 13–15 | 8 | 3/8 (37.5%) | 8/8 | 3/8 | 626,9 / 1 759,6 (8) |
| Làm mới lịch | 16–18 | 8 | 7/8 (87.5%) | 8/8 | 8/8 | 1 166,9 / 3 783,0 (8) |
| Thời tiết | 19–21 | 10 | 3/10 (30.0%) | 10/10 | 5/10 | 1 319,0 / 10 195,1 (10) |
| Ảnh web | 22–23 | 6 | 6/6 (100.0%) | 6/6 | 6/6 | 5 496,9 / 10 504,1 (6) |
| Vision | 24–24 | 2 | 2/2 (100.0%) | 2/2 | 2/2 | 519,6 / 525,6 (2) |
| Mở camera | 25–25 | 2 | 2/2 (100.0%) | 2/2 | 2/2 | 554,6 / 611,9 (2) |
| Chụp ảnh | 26–26 | 4 | 3/4 (75.0%) | 4/4 | 4/4 | 499,8 / 849,0 (4) |
| Mở phiên chụp | 27–27 | 2 | 2/2 (100.0%) | 2/2 | 2/2 | 1 701,1 / 1 775,1 (2) |
| Hủy chụp | 28–30 | 8 | 1/8 (12.5%) | 5/8 | 5/8 | 682,6 / 1 222,4 (8) |
| Nhạc | 31–33 | 8 | 3/8 (37.5%) | 8/8 | 7/8 | 2 279,5 / 4 741,7 (8) |
| Nhà thông minh | 34–36 | 10 | 8/10 (80.0%) | 9/10 | 9/10 | 1 086,5 / 5 727,5 (10) |
| Hệ thống | 37–39 | 10 | 2/10 (20.0%) | 6/10 | 6/10 | 951,5 / 1 537,2 (10) |

Có **35/39** câu đạt ở ít nhất một tệp và **27/39** câu đạt ở mọi tệp hiện có.

- **Vision** có P50 / P95 từ PCM đến kết quả cuối là 2 039,9 / 2 213,4 (2) ms. Số trong ngoặc là số lượt có mốc đo.
- **Xác nhận lưu JPEG** có P50 / P95 từ PCM đến kết quả cuối là 3 505,2 / 3 854,6 (4) ms. Số trong ngoặc là số lượt có mốc đo.

### Những ca cần xem lại

- **07** lỗi 1/2 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm NONE. Transcript khác câu gốc trong các lượt lỗi gồm “cầm quạt là ngày”.
- **14** lỗi 3/4 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm GET_CALENDAR. Transcript khác câu gốc trong các lượt lỗi gồm “lịch làm việc ngày 1”, “lịch làm việc ngày”.
- **15** lỗi 2/2 tệp. Đối chứng văn bản sai action. Phản hồi ở các lượt lỗi gồm GET_CALENDAR.
- **19** lỗi 2/4 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm SHOW_WEATHER. Transcript khác câu gốc trong các lượt lỗi gồm “thời tiết ở đà lạt ngày”, “thời tiết ở đà lạt ngày 1”.
- **20** lỗi 1/4 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm SHOW_WEATHER. Transcript khác câu gốc trong các lượt lỗi gồm “nhiệt độ ở sa”.
- **21** lỗi 2/2 tệp. Đối chứng văn bản sai action. Phản hồi ở các lượt lỗi gồm SHOW_WEATHER. Transcript khác câu gốc trong các lượt lỗi gồm “tối mai ở singapore có cần mang ô”.
- **28** lỗi 2/2 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm TAKE_PHOTO. Transcript khác câu gốc trong các lượt lỗi gồm “khủy soi gương”.
- **29** lỗi 1/2 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm SEARCH. Transcript khác câu gốc trong các lượt lỗi gồm “các máy ảnh”.
- **32** lỗi 1/4 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm PLAY_MEDIA. Transcript khác câu gốc trong các lượt lỗi gồm “pháp bài có chàng trai viết đen cây của phan mạnh quỳnh”.
- **36** lỗi 1/4 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm NONE. Transcript khác câu gốc trong các lượt lỗi gồm “mạch điều hòa ở 24 độ c”.
- **37** lỗi 2/4 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm NONE. Transcript khác câu gốc trong các lượt lỗi gồm “dầm loa”.
- **39** lỗi 2/2 tệp. Đối chứng văn bản đạt. Phản hồi ở các lượt lỗi gồm NONE. Transcript khác câu gốc trong các lượt lỗi gồm “bác ngương”, “thắt gương”.

## 4. Câu gốc và đối chứng văn bản

Cột action là kết quả trả về của backend. Với chụp và hủy trong phiên camera, mã có thể do controller tạo trực tiếp.

| ID | Câu gốc | Action kỳ vọng | Action văn bản | Kết quả văn bản | Phản hồi WebSocket |
| --- | --- | --- | --- | --- | --- |
| 01 | Tại sao mặt gương dễ bị mờ sau khi tắm? | NONE | NONE | Đạt | NONE · Mặt gương bị mờ sau khi tắm là do hơi nước nóng trong phòng ngưng tụ thành các hạt nước nhỏ li ti khi gặp bề mặt gương lạnh. |
| 02 | Gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì. | NONE | NONE | Đúng action, sai hoặc thiếu kết quả | NONE · Bạn có thể làm bánh mì ốp la kèm chút bơ và rau xanh, vừa nhanh gọn lại đủ chất cho buổi sáng. |
| 03 | Tôi nên chăm cây bạc hà trong phòng như thế nào? | NONE | NONE | Đạt | NONE · Cây bạc hà thích ánh sáng tán xạ, bạn nên đặt gần cửa sổ và tưới nước khi mặt đất bắt đầu khô. Hãy giữ đất tơi xốp, thoát nước tốt và tỉa cành thường xuyên để cây mọc xum xuê hơn. |
| 04 | Bạn xem giờ nhé. | GET_TIME | GET_TIME | Đạt | NONE · Bây giờ là 02:05. |
| 05 | Hãy xem giờ giúp tôi. | GET_TIME | GET_TIME | Đạt | NONE · Bây giờ là 02:05. |
| 06 | Đồng hồ của gương đang chỉ mấy giờ vậy? | GET_TIME | GET_TIME | Đạt | NONE · Bây giờ là 02:05. |
| 07 | Hôm qua là ngày mấy? | GET_DATE | GET_DATE | Đạt | NONE · Hôm qua là Thứ Tư, ngày 25/11/2026. |
| 08 | Ngày 29 tháng 2 năm 2028 là thứ mấy? | GET_DATE | GET_DATE | Đạt | NONE · Ngày 29/02/2028 là Thứ Ba, ngày 29/02/2028. |
| 09 | Thứ Bảy tuần sau là ngày bao nhiêu? | GET_DATE | GET_DATE | Đạt | NONE · Ngày 05/12/2026 là Thứ Bảy, ngày 05/12/2026. |
| 10 | Còn mấy ngày nữa đến Tết Trung Thu? | COUNTDOWN_HOLIDAY | COUNTDOWN_HOLIDAY | Đạt | NONE · Còn 293 ngày nữa đến Tết Trung Thu, vào ngày 15/09/2027. |
| 11 | Còn bao lâu nữa đến Ngày Quốc tế Lao động? | COUNTDOWN_HOLIDAY | COUNTDOWN_HOLIDAY | Đạt | NONE · Còn 156 ngày nữa đến Ngày Quốc tế Lao động, vào ngày 01/05/2027. |
| 12 | Mình còn phải đợi bao lâu mới tới Giỗ Tổ Hùng Vương? | COUNTDOWN_HOLIDAY | COUNTDOWN_HOLIDAY | Đạt | NONE · Còn 141 ngày nữa đến Giỗ Tổ Hùng Vương, vào ngày 16/04/2027. |
| 13 | Xem thời khóa biểu thứ Sáu. | GET_CALENDAR | GET_CALENDAR | Đạt | GET_CALENDAR · Ngày 27/11/2026 • Thứ sáu (27/11/2026), có 2 sự kiện. Sự kiện kiểm thử 1-8, 08:00 - 09:00. Sự kiện kiểm thử 1-15, 15:00 - 16:00. {"status": "available", "target_date": "2026-11-27", "count": 2} |
| 14 | Lịch làm việc ngày mốt. | GET_CALENDAR | GET_CALENDAR | Đạt | GET_CALENDAR · Ngày mốt • Thứ bảy (28/11/2026), có 1 sự kiện. Sự kiện kiểm thử 2-10, 10:00 - 11:00. {"status": "available", "target_date": "2026-11-28", "count": 1} |
| 15 | Sáng mai tôi có lịch gì cần chuẩn bị không? | GET_CALENDAR | NONE | Sai action | NONE · Tôi chưa hiểu rõ yêu cầu khi dịch vụ AI không khả dụng. Bạn nói cụ thể hơn nhé. |
| 16 | Tải lại lịch làm việc. | REFRESH_CALENDAR | REFRESH_CALENDAR | Đạt | NONE · Đã đồng bộ lịch với máy chủ. |
| 17 | Làm mới lại thời khóa biểu. | REFRESH_CALENDAR | REFRESH_CALENDAR | Đạt | NONE · Đã đồng bộ lịch với máy chủ. |
| 18 | Lịch trên gương có vẻ cũ, lấy bản mới từ máy chủ giúp tôi. | REFRESH_CALENDAR | REFRESH_CALENDAR | Đạt | NONE · Đã đồng bộ lịch với máy chủ. |
| 19 | Thời tiết ở Đà Lạt ngày mốt. | SHOW_WEATHER | SHOW_WEATHER | Đạt | WEATHER_RESULT · Ngày mốt tại Đà Lạt, nhiệt độ từ 17.5 đến 22.9 độ C, xác suất mưa 96 phần trăm. {"status": "available", "location": "Đà Lạt", "target_date": "2026-11-28"} |
| 20 | Nhiệt độ ở Sa Pa. | SHOW_WEATHER | SHOW_WEATHER | Đạt | WEATHER_RESULT · Thời tiết Sa Pa hiện tại 9.3 độ C, độ ẩm 95 phần trăm. {"status": "available", "location": "Sa Pa", "target_date": "2026-11-26"} |
| 21 | Tối mai ở Singapore có cần mang ô không? | SHOW_WEATHER | NONE | Sai action | NONE · Tôi chưa hiểu rõ yêu cầu khi dịch vụ AI không khả dụng. Bạn nói cụ thể hơn nhé. |
| 22 | Tìm ảnh về kiến trúc Chùa Một Cột. | SEARCH | SEARCH | Đạt | SEARCH · Dưới đây là hình ảnh và thông tin về Kiến trúc Chùa Một Cột. {"target": "web_image", "query": "kiến trúc Chùa Một Cột", "status": "available", "image_url": true} |
| 23 | Cho tôi xem ảnh chim bói cá. | SEARCH | SEARCH | Đạt | SEARCH · Dưới đây là hình ảnh và thông tin về Chim Bói Cá. {"target": "web_image", "query": "chim bói cá", "status": "available", "image_url": true} |
| 24 | Quét camera. | SEARCH | SEARCH | Đạt | SEARCH · available · Một chiếc ly sứ màu đỏ có quai được đặt trên nền màu be đơn sắc. · ly đỏ, quai cầm ly, miệng ly, nền màu be {"target": "camera"} |
| 25 | Bật máy ảnh. | TAKE_PHOTO | TAKE_PHOTO | Đạt | OPEN_PHOTO_PREVIEW · Đang mở camera. Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát. |
| 26 | Chụp hình. | START_PHOTO_COUNTDOWN | START_PHOTO_COUNTDOWN | Đạt | START_PHOTO_COUNTDOWN ·  PHOTO_CAPTURED · JPEG khớp |
| 27 | Tôi muốn chụp một tấm ảnh làm kỷ niệm. | TAKE_PHOTO | TAKE_PHOTO | Đạt | OPEN_PHOTO_PREVIEW · Đang mở camera. Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát. |
| 28 | Hủy soi gương. | CANCEL_PHOTO | CANCEL_PHOTO | Đạt | CANCEL_PHOTO · Đã hủy chụp ảnh. |
| 29 | Tắt máy ảnh. | CANCEL_PHOTO | CANCEL_PHOTO | Đạt | CANCEL_PHOTO · Đã hủy chụp ảnh. |
| 30 | Thôi, để lúc khác chụp nhé. | CANCEL_PHOTO | CANCEL_PHOTO | Đạt | CANCEL_PHOTO · Đã hủy chụp ảnh. |
| 31 | Nghe ca khúc Một Đêm Say của Thịnh Suy. | PLAY_MEDIA | PLAY_MEDIA | Đạt | PLAY_MEDIA · Đang mở bài Một Đêm Say. {"state": "playing", "title": "Một Đêm Say", "artist": "Thịnh Suy", "audio_url": true} |
| 32 | Phát bài Có Chàng Trai Viết Lên Cây của Phan Mạnh Quỳnh. | PLAY_MEDIA | PLAY_MEDIA | Đạt | PLAY_MEDIA · Đang mở bài Có Chàng Trai Viết Lên Cây. {"state": "playing", "title": "Có Chàng Trai Viết Lên Cây", "artist": "Phan Mạnh Quỳnh", "audio_url": true} |
| 33 | Tắt bài hát. | PLAY_MEDIA | PLAY_MEDIA | Đạt | PLAY_MEDIA · Đang gửi yêu cầu dừng nhạc. {"state": "stopped", "title": "", "artist": "", "audio_url": false} |
| 34 | Bật đèn nhà bếp. | SMART_HOME | SMART_HOME | Đạt | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Đèn nhà bếp", "status": "ON"}]} |
| 35 | Tắt máy lạnh. | SMART_HOME | SMART_HOME | Đạt | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Điều hòa", "status": "OFF"}]} |
| 36 | Đặt điều hòa ở 24 độ C. | SMART_HOME | SMART_HOME | Đạt | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "điều hòa", "status": "ON", "temperature": 24}]} |
| 37 | Giảm loa. | SYSTEM | SYSTEM | Đạt | VOLUME_RESULT · {"volume": 0.4} |
| 38 | Chỉnh âm lượng 45 phần trăm. | SYSTEM | SYSTEM | Đạt | VOLUME_RESULT · {"volume": 0.45} |
| 39 | Tắt gương. | SYSTEM | SYSTEM | Đạt | state=0 · {"state": 0} |

## 5. Kết quả từng tệp

| Tệp | Giọng | Âm thanh (s) | Transcript auto | Lỗi token | Nguồn STT / NLU | STT | NLU | Tác vụ | Tổng | Action NLU → backend | Phản hồi WebSocket | Kết quả |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `01_v1_thien_tam_duc.wav` | Thiền Tâm Đức | 2.96 | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | Google / Tier 3: Gemini Flash (gemini-3.5-flash-lite) | 1 326,7 | 2 517,7 | 0,6 | 3 845,7 | NONE → NONE | NONE · Mặt gương bị mờ sau khi tắm là do hơi nước ấm trong phòng ngưng tụ thành các hạt nước nhỏ li ti khi chạm vào bề mặt gương lạnh. | Đạt |
| `01_v1_thien_tam_duc.mp3` | Thiền Tâm Đức | 2.96 | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 316,3 | 548,2 | 0,4 | 1 865,6 | NONE → NONE | NONE · Mặt gương dễ bị mờ sau khi tắm là do hơi nước nóng từ phòng tắm bay lên và gặp bề mặt gương lạnh. Khi đó, hơi nước ngưng tụ thành những hạt nước li ti bám trên bề mặt, tạo thành một lớp sương mù khiến gương bị mờ. | Đạt |
| `01_v2_doan_trang.wav` | Đoan Trang | 2.48 | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 343,6 | 568,2 | 0,7 | 1 913,6 | NONE → NONE | NONE · Mặt gương dễ bị mờ sau khi tắm là do hơi nước nóng từ phòng tắm bay lên và gặp bề mặt gương lạnh. Hơi nước này ngưng tụ thành những hạt nước li ti bám trên bề mặt, làm tán xạ ánh sáng và khiến gương bị mờ. Hiện tượng này sẽ tự hết khi hơi nước bay hơi hoặc khi bạn lau khô gương. | Đạt |
| `01_v2_doan_trang.mp3` | Đoan Trang | 2.48 | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 725,9 | 568,4 | 0,6 | 2 295,5 | NONE → NONE | NONE · Mặt gương dễ bị mờ sau khi tắm là do hơi nước nóng từ phòng tắm bay lên và gặp bề mặt gương lạnh. Khi đó, hơi nước ngưng tụ thành những hạt nước li ti bám trên bề mặt, khiến ánh sáng bị tán xạ và làm gương bị mờ. | Đạt |
| `02_v1_truc_ly.wav` | Trúc Ly | 2.72 | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì | 0/13 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 366,0 | 564,8 | 0,5 | 1 932,0 | NONE → NONE | NONE · Bạn có thể thử làm bánh mì ốp la nhanh gọn. Chỉ cần chiên trứng ốp la với một chút dầu ăn, sau đó đặt lên ổ bánh mì đã cắt đôi và nướng sơ cho nóng hổi. Bạn có thể thêm rau thơm, dưa leo hoặc một chút tương ớt để tăng hương vị. Bữa sáng này chỉ mất khoảng 5 đến 10 phút là xong. | Đạt |
| `02_v1_truc_ly.mp3` | Trúc Ly | 2.72 | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì | 0/13 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 411,5 | 584,4 | 0,6 | 1 997,4 | NONE → NONE | NONE · Bạn có thể thử làm bánh mì trứng kiểu Pháp nhanh gọn. Chỉ cần đập trứng vào chảo, thêm chút bơ và gia vị, sau đó kẹp vào ổ bánh mì nóng hổi. Nếu thích, bạn có thể thêm rau thơm hoặc một lát cà chua để bữa sáng thêm phần tươi mới và đầy đủ dinh dưỡng. | Đạt |
| `02_v2_pham_tuyen.wav` | Phạm Tuyên | 2.96 | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì. | 0/13 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 672,3 | 513,4 | 0,6 | 1 187,2 | NONE → NONE | NONE · Bạn có thể thử làm bánh mì ốp la nhanh. Chỉ cần chiên trứng ốp la trong chảo nóng, đặt lên ổ bánh mì đã cắt đôi, thêm chút muối, tiêu và rau thơm là có ngay một bữa sáng đầy đủ dinh dưỡng và tiện lợi. | Đạt |
| `02_v2_pham_tuyen.mp3` | Phạm Tuyên | 2.96 | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì | 0/13 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 458,9 | 468,9 | 0,4 | 1 929,0 | NONE → NONE | NONE · Bạn có thể thử làm bánh mì nướng bơ với trứng ốp la, hoặc làm salad trứng trộn với rau xanh và kẹp vào bánh mì. Đây là những cách chế biến nhanh gọn, chỉ mất khoảng 5 đến 10 phút là xong. | Đạt |
| `03_v1_pham_tuyen.wav` | Phạm Tuyên | 2.56 | tôi nên chăm cây bạc hà trong phòng như thế nào? | 0/11 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 584,6 | 576,7 | 0,5 | 1 162,5 | NONE → NONE | NONE · Để chăm cây bạc hà trong phòng, bạn nên đặt cây ở nơi có ánh sáng gián tiếp hoặc ánh sáng tự nhiên nhẹ, tránh nắng gắt trực tiếp. Hãy tưới nước khi lớp đất mặt khô, đảm bảo chậu có lỗ thoát nước để tránh úng rễ. Bạn cũng nên cắt tỉa thường xuyên để cây phát triển tốt và có thể bón phân hữu cơ loãng mỗi tháng một lần. | Đạt |
| `03_v1_pham_tuyen.mp3` | Phạm Tuyên | 2.56 | tôi nên chăm cây bạc hà trong phòng như thế nào? | 0/11 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 617,9 | 576,1 | 0,5 | 1 195,2 | NONE → NONE | NONE · Để chăm cây bạc hà trong phòng, bạn cần đặt cây ở nơi có ánh sáng gián tiếp hoặc ánh sáng tự nhiên nhẹ, tránh nắng gắt trực tiếp. Hãy tưới nước khi lớp đất mặt khô, đảm bảo chậu có lỗ thoát nước để tránh úng rễ. Bạn cũng nên cắt tỉa thường xuyên để cây phát triển tốt và thu hoạch lá. Nếu không khí trong phòng quá khô, bạn có thể phun sương nhẹ cho lá cây. | Đạt |
| `04_v1_quynh_anh.wav` | Quỳnh Anh | 1.28 | bạn xem giờ nhé! | 0/4 | Groq / Tier 1: Validated Local | 605,3 | 0,1 | 0,4 | 606,4 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:01. | Đạt |
| `04_v1_quynh_anh.mp3` | Quỳnh Anh | 1.28 | bạn xem giờ nhé! | 0/4 | Groq / Tier 1: Validated Local | 547,1 | 0,1 | 0,5 | 548,7 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:03. | Đạt |
| `05_v1_adam.wav` | Adam | 1.36 | hãy xem giờ giúp tôi. | 0/5 | Groq / Tier 1: Validated Local | 554,2 | 0,1 | 0,4 | 555,3 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:04. | Đạt |
| `05_v1_adam.mp3` | Adam | 1.36 | hãy xem giờ giúp tôi | 0/5 | Google / Tier 1: Validated Local | 951,8 | 0,1 | 0,4 | 952,8 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:04. | Đạt |
| `06_v1_thien_minh.wav` | Thiện Minh | 2.00 | đồng hồ của hương đang chỉ mấy giờ vậy? | 1/9 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 601,7 | 488,3 | 0,5 | 1 091,2 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:02. | Đạt |
| `06_v1_thien_minh.mp3` | Thiện Minh | 2.00 | đồng hồ của hương đang chỉ mấy giờ vậy? | 1/9 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 562,0 | 423,3 | 0,8 | 986,8 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:03. | Đạt |
| `06_v2_ngoc_huyen.wav` | Ngọc Huyền | 2.16 | đồng hồ của gương đang chỉ mấy giờ vậy | 0/9 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 310,5 | 396,4 | 0,9 | 1 708,7 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:02. | Đạt |
| `06_v2_ngoc_huyen.mp3` | Ngọc Huyền | 2.16 | đồng hồ của gương đang chỉ mấy giờ vậy? | 0/9 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 546,1 | 411,5 | 0,5 | 958,8 | GET_TIME → GET_TIME | NONE · Bây giờ là 02:01. | Đạt |
| `07_v1_minh_triet.wav` | Minh Triết | 1.20 | cầm quạt là ngày | 3/5 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 907,7 | 708,7 | 0,5 | 1 617,5 | NONE → NONE | NONE · Có vẻ như bạn đang hỏi về một ngày lễ hoặc sự kiện nào đó, nhưng cụm từ 'cầm quạt là ngày' không rõ nghĩa. Bạn có thể hỏi lại cụ thể hơn về ngày lễ hoặc sự kiện bạn muốn tìm hiểu không? | Sai action |
| `07_v1_minh_triet.mp3` | Minh Triết | 1.20 | hôm qua là ngày mấy | 0/5 | local / Tier 1: Validated Local | 3 517,7 | 0,1 | 0,4 | 3 519,0 | GET_DATE → GET_DATE | NONE · Hôm qua là Thứ Tư, ngày 25/11/2026. | Đạt |
| `08_v1_thuc_doan.wav` | Thục Đoan | 3.68 | ngày 29 tháng 2 năm 2028 là thứ mấy? | 0/9 | Groq / Tier 1: Validated Local | 821,7 | 0,1 | 1,1 | 823,6 | GET_DATE → GET_DATE | NONE · Ngày 29/02/2028 là Thứ Ba, ngày 29/02/2028. | Đạt |
| `08_v1_thuc_doan.mp3` | Thục Đoan | 3.68 | ngày 29 tháng 2 năm 2028 là thứ mấy? | 0/9 | Groq / Tier 1: Validated Local | 651,2 | 0,1 | 0,6 | 652,8 | GET_DATE → GET_DATE | NONE · Ngày 29/02/2028 là Thứ Ba, ngày 29/02/2028. | Đạt |
| `08_v2_quoc_tuan.wav` | Quốc Tuấn | 3.52 | ngày 29 tháng 2 năm 2028 là thứ mấy | 0/9 | Google / Tier 1: Validated Local | 1 566,3 | 0,1 | 0,4 | 1 567,5 | GET_DATE → GET_DATE | NONE · Ngày 29/02/2028 là Thứ Ba, ngày 29/02/2028. | Đạt |
| `08_v2_quoc_tuan.mp3` | Quốc Tuấn | 3.52 | ngày 29 tháng 2 năm 2028 là thứ mấy? | 0/9 | Groq / Tier 1: Validated Local | 767,5 | 2,2 | 1,7 | 772,7 | GET_DATE → GET_DATE | NONE · Ngày 29/02/2028 là Thứ Ba, ngày 29/02/2028. | Đạt |
| `09_v1_thuc_doan.wav` | Thục Đoan | 2.24 | thứ bảy tuần sau là ngày bao nhiêu? | 0/8 | Groq / Tier 1: Validated Local | 576,6 | 0,1 | 0,4 | 577,8 | GET_DATE → GET_DATE | NONE · Ngày 05/12/2026 là Thứ Bảy, ngày 05/12/2026. | Đạt |
| `09_v1_thuc_doan.mp3` | Thục Đoan | 2.24 | thứ bảy tuần sau là ngày bao nhiêu | 0/8 | Google / Tier 1: Validated Local | 1 270,8 | 0,1 | 0,8 | 1 272,5 | GET_DATE → GET_DATE | NONE · Ngày 05/12/2026 là Thứ Bảy, ngày 05/12/2026. | Đạt |
| `10_v1_thai_son.wav` | Thái Sơn | 2.00 | còn còn bao nhiêu ngày nữa đến tết trung thu | 3/8 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 576,5 | 626,5 | 0,5 | 1 204,2 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 293 ngày nữa đến Tết Trung Thu, vào ngày 15/09/2027. | Đạt |
| `10_v1_thai_son.mp3` | Thái Sơn | 2.00 | còn còn bao nhiêu ngày nữa đến tết trung thu | 3/8 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 640,6 | 510,6 | 1,1 | 1 153,0 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 293 ngày nữa đến Tết Trung Thu, vào ngày 15/09/2027. | Đạt |
| `11_v1_ngoc_linh.wav` | Ngọc Linh | 2.32 | còn còn bao nhiêu ngày nữa đến ngày quốc tế lao động | 3/10 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 159,5 | 592,7 | 0,5 | 1 753,4 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 156 ngày nữa đến Ngày Quốc tế Lao động, vào ngày 01/05/2027. | Đạt |
| `11_v1_ngoc_linh.mp3` | Ngọc Linh | 2.32 | còn còn bao nhiêu ngày nữa đến ngày quốc tế lao động | 3/10 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 598,9 | 454,1 | 0,5 | 1 055,5 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 156 ngày nữa đến Ngày Quốc tế Lao động, vào ngày 01/05/2027. | Đạt |
| `12_v1_minh_triet.wav` | Minh Triết | 2.48 | mình còn phải đợi bao lâu mới tới vụ tổ hùng | 2/12 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 482,3 | 418,6 | 1,4 | 1 903,1 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 141 ngày nữa đến Giỗ Tổ Hùng Vương, vào ngày 16/04/2027. | Đạt |
| `12_v1_minh_triet.mp3` | Minh Triết | 2.48 | mình còn phải đợi bao lâu mới tới vô tổng hùng dương | 3/12 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 658,2 | 575,7 | 0,5 | 1 235,3 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 141 ngày nữa đến Giỗ Tổ Hùng Vương, vào ngày 16/04/2027. | Đạt |
| `12_v2_my_duyen.wav` | Mỹ Duyên | 3.68 | mình còn phải đợi bao lâu mới tới vỗ tổ hùng vương? | 1/12 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 667,4 | 443,4 | 0,7 | 1 112,5 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 141 ngày nữa đến Giỗ Tổ Hùng Vương, vào ngày 16/04/2027. | Đạt |
| `12_v2_my_duyen.mp3` | Mỹ Duyên | 3.68 | mình còn phải đợi bao lâu mới tới giỗ tổ hùng vương | 0/12 | Google / Tier 3: Gemini Flash (gemini-3.5-flash-lite) | 1 411,8 | 2 552,9 | 0,6 | 3 966,0 | COUNTDOWN_HOLIDAY → COUNTDOWN_HOLIDAY | NONE · Còn 141 ngày nữa đến Giỗ Tổ Hùng Vương, vào ngày 16/04/2027. | Đạt |
| `13_v1_thien_minh.wav` | Thiện Minh | 1.52 | xem thời khóa biểu thứ 6. | 1/6 | Groq / Tier 1: Validated Local | 541,5 | 0,1 | 1,2 | 543,4 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Ngày 27/11/2026 • Thứ sáu (27/11/2026), có 2 sự kiện. Sự kiện kiểm thử 1-8, 08:00 - 09:00. Sự kiện kiểm thử 1-15, 15:00 - 16:00. {"status": "available", "target_date": "2026-11-27", "count": 2} | Đạt |
| `13_v1_thien_minh.mp3` | Thiện Minh | 1.52 | xem thời khóa biểu thứ 6. | 1/6 | Groq / Tier 1: Validated Local | 651,2 | 0,1 | 2,5 | 654,4 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Ngày 27/11/2026 • Thứ sáu (27/11/2026), có 2 sự kiện. Sự kiện kiểm thử 1-8, 08:00 - 09:00. Sự kiện kiểm thử 1-15, 15:00 - 16:00. {"status": "available", "target_date": "2026-11-27", "count": 2} | Đạt |
| `14_v1_thuc_doan.wav` | Thục Đoan | 1.36 | lịch làm việc ngày | 1/5 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 077,0 | 453,5 | 1,7 | 1 533,1 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Hôm nay • Thứ năm (26/11/2026), có 1 sự kiện. Sự kiện kiểm thử 0-10, 10:00 - 11:00. {"status": "available", "target_date": "2026-11-26", "count": 1} | Đúng action, sai hoặc thiếu kết quả |
| `14_v1_thuc_doan.mp3` | Thục Đoan | 1.36 | lịch làm việc ngày mốt | 0/5 | Groq / Tier 1: Validated Local | 581,3 | 0,1 | 1,6 | 583,7 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Ngày mốt • Thứ bảy (28/11/2026), có 1 sự kiện. Sự kiện kiểm thử 2-10, 10:00 - 11:00. {"status": "available", "target_date": "2026-11-28", "count": 1} | Đạt |
| `14_v2_pham_tuyen.wav` | Phạm Tuyên | 1.44 | lịch làm việc ngày 1 | 1/5 | Groq / Tier 1: Validated Local | 597,8 | 0,1 | 0,9 | 599,4 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Ngày 01/11/2026 • Chủ nhật (01/11/2026), không có sự kiện trong dữ liệu lịch. {"status": "available", "target_date": "2026-11-01", "count": 0} | Đúng action, sai hoặc thiếu kết quả |
| `14_v2_pham_tuyen.mp3` | Phạm Tuyên | 1.44 | lịch làm việc ngày 1 | 1/5 | Groq / Tier 1: Validated Local | 575,5 | 0,1 | 1,6 | 578,1 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Ngày 01/11/2026 • Chủ nhật (01/11/2026), không có sự kiện trong dữ liệu lịch. {"status": "available", "target_date": "2026-11-01", "count": 0} | Đúng action, sai hoặc thiếu kết quả |
| `15_v1_quynh_anh.wav` | Quỳnh Anh | 2.32 | sáng mai tôi có lịch gì cần chuẩn bị không? | 0/10 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 779,7 | 469,0 | 2,7 | 1 252,1 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Ngày mai • Thứ sáu (27/11/2026), có 2 sự kiện. Sự kiện kiểm thử 1-8, 08:00 - 09:00. Sự kiện kiểm thử 1-15, 15:00 - 16:00. {"status": "available", "target_date": "2026-11-27", "count": 2} | Thiếu lọc buổi sáng |
| `15_v1_quynh_anh.mp3` | Quỳnh Anh | 2.32 | sáng mai tôi có lịch gì cần chuẩn bị không | 0/10 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 253,2 | 504,1 | 1,6 | 1 759,6 | GET_CALENDAR → GET_CALENDAR | GET_CALENDAR · Ngày mai • Thứ sáu (27/11/2026), có 2 sự kiện. Sự kiện kiểm thử 1-8, 08:00 - 09:00. Sự kiện kiểm thử 1-15, 15:00 - 16:00. {"status": "available", "target_date": "2026-11-27", "count": 2} | Thiếu lọc buổi sáng |
| `16_v1_quoc_tuan.wav` | Quốc Tuấn | 1.12 | tải lại lịch làm việc. | 0/5 | Groq / Tier 1: Validated Local | 612,2 | 0,1 | 0,5 | 613,6 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `16_v1_quoc_tuan.mp3` | Quốc Tuấn | 1.12 | tải lại lịch làm việc | 0/5 | Google / Tier 1: Validated Local | 1 087,5 | 0,1 | 0,5 | 1 088,7 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `17_v1_kim_thanh.wav` | Kim Thanh | 2.16 | làm mới lại thời khóa biểu | 0/6 | Google / Tier 1: Validated Local | 1 137,9 | 0,1 | 0,6 | 1 139,5 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `17_v1_kim_thanh.mp3` | Kim Thanh | 2.16 | làm mới lại thời khóa biểu | 0/6 | Google / Tier 1: Validated Local | 1 157,9 | 0,1 | 0,4 | 1 159,1 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `18_v1_quoc_tuan.wav` | Quốc Tuấn | 3.36 | lịch trên gương có vẻ cũ, lấy bản mới từ máy chủ giúp tôi. | 0/14 | Groq / Tier 3: Gemini Flash (gemini-3.5-flash-lite) | 647,1 | 3 134,5 | 0,4 | 3 783,0 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `18_v1_quoc_tuan.mp3` | Quốc Tuấn | 3.36 | lịch trên gương có vẻ cũ, lấy bản mới từ máy chủ giúp tôi. | 0/14 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 704,8 | 583,2 | 0,5 | 1 289,3 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `18_v2_mai_anh.wav` | Mai Anh | 3.68 | lịch trên gương có phải cũ lấy bản mới từ máy chủ giúp tôi | 1/14 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 600,7 | 1 065,3 | 0,5 | 2 667,3 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `18_v2_mai_anh.mp3` | Mai Anh | 3.68 | lịch trên gương có vẻ cũ, lấy bản mới từ máy chủ giúp tôi. | 0/14 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 722,5 | 451,2 | 0,4 | 1 174,8 | REFRESH_CALENDAR → REFRESH_CALENDAR | NONE · Đã đồng bộ lịch với máy chủ. | Đạt |
| `19_v1_minh_duc.wav` | Minh Đức | 1.76 | thời tiết ở đà lạt ngày 1 | 1/7 | Groq / Tier 1: Validated Local | 567,9 | 0,2 | 671,7 | 1 240,5 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Chưa lấy được dữ liệu thời tiết. Bạn thử lại sau nhé. {"status": "unavailable", "location": "Đà Lạt", "target_date": "2026-11-01"} | Đúng action, sai hoặc thiếu kết quả |
| `19_v1_minh_duc.mp3` | Minh Đức | 1.76 | thời tiết ở đà lạt ngày | 1/7 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 097,4 | 451,5 | 665,9 | 2 215,5 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Thời tiết Đà Lạt hiện tại 15.5 độ C, độ ẩm 96 phần trăm. {"status": "available", "location": "Đà Lạt", "target_date": "2026-11-26"} | Đúng action, sai hoặc thiếu kết quả |
| `19_v2_thuc_doan.wav` | Thục Đoan | 1.68 | thời tiết ở đà lạt ngày mốt | 0/7 | Groq / Tier 1: Validated Local | 598,5 | 0,1 | 729,5 | 1 328,8 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Ngày mốt tại Đà Lạt, nhiệt độ từ 17.4 đến 22.2 độ C, xác suất mưa 96 phần trăm. {"status": "available", "location": "Đà Lạt", "target_date": "2026-11-28"} | Đạt |
| `19_v2_thuc_doan.mp3` | Thục Đoan | 1.68 | thời tiết ở đà lạt ngày mốt | 0/7 | Groq / Tier 1: Validated Local | 567,9 | 0,1 | 667,5 | 1 236,3 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Ngày mốt tại Đà Lạt, nhiệt độ từ 17.4 đến 22.2 độ C, xác suất mưa 96 phần trăm. {"status": "available", "location": "Đà Lạt", "target_date": "2026-11-28"} | Đạt |
| `20_v1_ngoc_linh.wav` | Ngọc Linh | 1.28 | nhiệt độ ở sapa | 2/5 | Groq / Tier 1: Validated Local | 526,2 | 0,1 | 710,0 | 1 237,0 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Thời tiết Sa Pa hiện tại 9.3 độ C, độ ẩm 95 phần trăm. {"status": "available", "location": "Sa Pa", "target_date": "2026-11-26"} | Đạt |
| `20_v1_ngoc_linh.mp3` | Ngọc Linh | 1.28 | nhiệt độ ở sa | 1/5 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 040,2 | 923,2 | 1 835,2 | 3 799,2 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Thời tiết Sá hiện tại 8.1 độ C, độ ẩm 94 phần trăm. {"status": "available", "location": "Sá", "target_date": "2026-11-26"} | Đúng action, sai hoặc thiếu kết quả |
| `20_v2_minh_triet.wav` | Minh Triết | 1.36 | nhiệt độ ở sapa | 2/5 | Groq / Tier 1: Validated Local | 590,2 | 1,6 | 656,1 | 1 248,6 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Thời tiết Sa Pa hiện tại 7.8 độ C, độ ẩm 99 phần trăm. {"status": "available", "location": "Sa Pa", "target_date": "2026-11-26"} | Đạt |
| `20_v2_minh_triet.mp3` | Minh Triết | 1.36 | nhiệt độ ở sapa | 2/5 | Groq / Tier 1: Validated Local | 563,8 | 0,1 | 744,8 | 1 309,2 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Thời tiết Sa Pa hiện tại 7.8 độ C, độ ẩm 99 phần trăm. {"status": "available", "location": "Sa Pa", "target_date": "2026-11-26"} | Đạt |
| `21_v1_minh_triet.wav` | Minh Triết | 2.24 | tối mai ở singapore có cần mang ô không? | 0/9 | Groq / Tier 3: Gemini Flash (gemini-3.5-flash-lite) | 671,4 | 2 782,6 | 6 740,6 | 10 195,1 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Ngày mai tại Singapore, nhiệt độ từ 24.3 đến 29.3 độ C, xác suất mưa 92 phần trăm. {"status": "available", "location": "Singapore", "target_date": "2026-11-27"} | Dự báo cả ngày, thiếu mốc buổi tối |
| `21_v1_minh_triet.mp3` | Minh Triết | 2.24 | tối mai ở singapore có cần mang ô | 1/9 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 347,8 | 435,3 | 1 803,5 | 3 587,3 | SHOW_WEATHER → SHOW_WEATHER | WEATHER_RESULT · Ngày mai tại Singapore, nhiệt độ từ 24.3 đến 29.3 độ C, xác suất mưa 92 phần trăm. {"status": "available", "location": "Singapore", "target_date": "2026-11-27"} | Dự báo cả ngày, thiếu mốc buổi tối |
| `22_v1_ngoc_linh.wav` | Ngọc Linh | 2.00 | tìm ảnh về kiến trúc chùa một cột | 0/8 | Groq / Tier 1: Validated Local | 556,8 | 0,1 | 9 946,5 | 10 504,1 | SEARCH → SEARCH | SEARCH · Dưới đây là hình ảnh và thông tin về Kiến Trúc Chùa Một Cột. {"target": "web_image", "query": "kiến trúc chùa một cột", "status": "available", "image_url": true} | Đạt |
| `22_v1_ngoc_linh.mp3` | Ngọc Linh | 2.00 | tìm ảnh về kiến trúc chùa một cột | 0/8 | Groq / Tier 1: Validated Local | 623,0 | 0,1 | 4 168,0 | 4 791,8 | SEARCH → SEARCH | SEARCH · Dưới đây là hình ảnh và thông tin về Chùa Một Cột. {"target": "web_image", "query": "kiến trúc chùa một cột", "status": "available", "image_url": true} | Đạt |
| `23_v1_thien_minh.wav` | Thiện Minh | 1.76 | cho tôi xem ảnh chim bói cá | 0/7 | Google / Tier 1: Validated Local | 1 009,5 | 0,2 | 1 885,4 | 2 896,0 | SEARCH → SEARCH | SEARCH · Dưới đây là hình ảnh và thông tin về Chim Bói Cá. {"target": "web_image", "query": "chim bói cá", "status": "available", "image_url": true} | Đạt |
| `23_v1_thien_minh.mp3` | Thiện Minh | 1.76 | cho tôi xem ảnh chim bói cá | 0/7 | Google / Tier 1: Validated Local | 1 400,5 | 0,1 | 3 966,7 | 5 368,4 | SEARCH → SEARCH | SEARCH · Dưới đây là hình ảnh và thông tin về Chim Bói Cá. {"target": "web_image", "query": "chim bói cá", "status": "available", "image_url": true} | Đạt |
| `23_v2_thuy_dung.wav` | Thùy Dung | 1.60 | cho tôi xem ảnh chim bói cá | 0/7 | Google / Tier 1: Validated Local | 1 100,0 | 0,1 | 4 524,8 | 5 625,4 | SEARCH → SEARCH | SEARCH · Dưới đây là hình ảnh và thông tin về Chim Bói Cá. {"target": "web_image", "query": "chim bói cá", "status": "available", "image_url": true} | Đạt |
| `23_v2_thuy_dung.mp3` | Thùy Dung | 1.60 | cho tôi xem ảnh chim bói cá | 0/7 | Google / Tier 1: Validated Local | 1 082,1 | 0,1 | 4 591,5 | 5 674,4 | SEARCH → SEARCH | SEARCH · Dưới đây là hình ảnh và thông tin về Chim Bói Cá. {"target": "web_image", "query": "chim bói cá", "status": "available", "image_url": true} | Đạt |
| `24_v1_ngoc_huyen.wav` | Ngọc Huyền | 0.96 | quét camera. | 0/2 | Groq / Tier 1: Validated Local | 511,7 | 0,1 | 0,7 | 513,6 | SEARCH → SEARCH | SEARCH · available · Hình ảnh minh họa một chiếc cốc màu đỏ có quai. · cốc, quai cốc, đáy cốc {"target": "camera"} · Đến kết quả Vision 2 213,4 ms | Đạt |
| `24_v1_ngoc_huyen.mp3` | Ngọc Huyền | 0.96 | quét camera. | 0/2 | Groq / Tier 1: Validated Local | 524,6 | 0,1 | 0,3 | 525,6 | SEARCH → SEARCH | SEARCH · available · Hình ảnh minh họa một chiếc cốc màu đỏ đơn giản. · Cốc đỏ, Quai cốc, Miệng cốc {"target": "camera"} · Đến kết quả Vision 1 866,5 ms | Đạt |
| `25_v1_ngoc_huyen.wav` | Ngọc Huyền | 1.04 | bật máy ảnh | 0/3 | Groq / Tier 1: Validated Local | 610,5 | 0,1 | 0,6 | 611,9 | TAKE_PHOTO → TAKE_PHOTO | OPEN_PHOTO_PREVIEW · Đang mở camera. Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát. | Đạt |
| `25_v1_ngoc_huyen.mp3` | Ngọc Huyền | 1.04 | bật máy ảnh | 0/3 | Groq / Tier 1: Validated Local | 496,2 | 0,1 | 0,5 | 497,3 | TAKE_PHOTO → TAKE_PHOTO | OPEN_PHOTO_PREVIEW · Đang mở camera. Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát. | Đạt |
| `26_v1_mai_anh.wav` | Mai Anh | 0.80 | chụp hình | 0/2 | Groq / — | 511,5 | — | — | 514,2 | — → START_PHOTO_COUNTDOWN | START_PHOTO_COUNTDOWN ·  PHOTO_CAPTURED · JPEG khớp · Đến lưu JPEG 3 519,3 ms | Đạt |
| `26_v1_mai_anh.mp3` | Mai Anh | 0.80 | chụp ảnh | 1/2 | Google / — | 847,9 | — | — | 849,0 | — → START_PHOTO_COUNTDOWN | START_PHOTO_COUNTDOWN ·  PHOTO_CAPTURED · JPEG khớp · Đến lưu JPEG 3 854,6 ms | Đạt |
| `26_v2_minh_duc.wav` | Minh Đức | 0.72 | chụp hình | 0/2 | Groq / — | 458,3 | — | — | 459,4 | — → START_PHOTO_COUNTDOWN | START_PHOTO_COUNTDOWN ·  PHOTO_CAPTURED · JPEG khớp · Đến lưu JPEG 3 466,8 ms | Đạt |
| `26_v2_minh_duc.mp3` | Minh Đức | 0.72 | chụp hình | 0/2 | Groq / — | 484,6 | — | — | 485,5 | — → START_PHOTO_COUNTDOWN | START_PHOTO_COUNTDOWN ·  PHOTO_CAPTURED · JPEG khớp · Đến lưu JPEG 3 491,1 ms | Đạt |
| `27_v1_duc_tri.wav` | Đức Trí | 2.48 | tôi muốn chụp một tấm ảnh làm kỷ niệm | 0/9 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 227,2 | 398,8 | 0,5 | 1 627,1 | TAKE_PHOTO → TAKE_PHOTO | OPEN_PHOTO_PREVIEW · Đang mở camera. Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát. | Đạt |
| `27_v1_duc_tri.mp3` | Đức Trí | 2.48 | tôi muốn chụp một tấm ảnh làm kỷ niệm | 0/9 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 304,0 | 469,3 | 0,7 | 1 775,1 | TAKE_PHOTO → TAKE_PHOTO | OPEN_PHOTO_PREVIEW · Đang mở camera. Nói chụp ảnh khi sẵn sàng hoặc hủy để thoát. | Đạt |
| `28_v1_my_duyen.wav` | Mỹ Duyên | 1.12 | khủy soi gương | 1/3 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 557,0 | 456,8 | -457,0 | 558,0 | TAKE_PHOTO → TAKE_PHOTO | CANCEL_PHOTO · Đã hủy chụp ảnh. | Sai action |
| `28_v1_my_duyen.mp3` | Mỹ Duyên | 1.12 | khủy soi gương | 1/3 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 567,0 | 557,2 | -557,4 | 568,1 | TAKE_PHOTO → TAKE_PHOTO | CANCEL_PHOTO · Đã hủy chụp ảnh. | Sai action |
| `29_v1_kim_thanh.wav` | Kim Thanh | 1.36 | các máy ảnh | 1/3 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 553,1 | 409,2 | -409,5 | 556,1 | SEARCH → SEARCH | CANCEL_PHOTO · Đã hủy chụp ảnh. | Sai action |
| `29_v1_kim_thanh.mp3` | Kim Thanh | 1.36 | tắt máy ảnh | 0/3 | Google / — | 944,6 | — | — | 945,5 | — → CANCEL_PHOTO | CANCEL_PHOTO · Đã hủy chụp ảnh. | Đạt |
| `30_v1_pham_tuyen.wav` | Phạm Tuyên | 1.76 | thôi, để lúc khác chụp nha. | 1/6 | Groq / — | 752,9 | — | — | 753,6 | — → CANCEL_PHOTO | CANCEL_PHOTO · Đã hủy chụp ảnh. | Đạt |
| `30_v1_pham_tuyen.mp3` | Phạm Tuyên | 1.76 | thôi, để lúc khác chụp nha. | 1/6 | Groq / — | 610,5 | — | — | 611,6 | — → CANCEL_PHOTO | CANCEL_PHOTO · Đã hủy chụp ảnh. | Đạt |
| `30_v2_duc_tri.wav` | Đức Trí | 2.16 | thôi để lúc khác chụp nha | 1/6 | Google / — | 1 221,7 | — | — | 1 222,4 | — → CANCEL_PHOTO | CANCEL_PHOTO · Đã hủy chụp ảnh. | Đạt |
| `30_v2_duc_tri.mp3` | Đức Trí | 2.16 | thôi để lúc khác chụp nha | 1/6 | Google / — | 1 112,6 | — | — | 1 113,3 | — → CANCEL_PHOTO | CANCEL_PHOTO · Đã hủy chụp ảnh. | Đạt |
| `31_v1_mai_anh.wav` | Mai Anh | 2.32 | nghe ca khúc một đêm say của thịnh suy | 0/9 | Groq / Tier 1: Validated Local | 644,2 | 0,3 | 33,5 | 679,0 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Đang mở bài Một Đêm Say. {"state": "playing", "title": "Một Đêm Say", "artist": "Thịnh Suy", "audio_url": true} | Đạt |
| `31_v1_mai_anh.mp3` | Mai Anh | 2.32 | nghe ca khúc một đêm say của thịnh suy | 0/9 | Groq / Tier 1: Validated Local | 588,0 | 0,6 | 2 738,7 | 3 328,1 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Đang mở bài Một Đêm Say. {"state": "playing", "title": "Một Đêm Say", "artist": "Thịnh Suy", "audio_url": true} | Đạt |
| `32_v1_thai_son.wav` | Thái Sơn | 3.28 | hát bài có chàng trai viết lên cây của phan mạnh quỳnh | 1/12 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 2 178,6 | 470,0 | 10,8 | 2 660,1 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Đang mở bài Có Chàng Trai Viết Lên Cây. {"state": "playing", "title": "Có Chàng Trai Viết Lên Cây", "artist": "Phan Mạnh Quỳnh", "audio_url": true} | Đạt |
| `32_v1_thai_son.mp3` | Thái Sơn | 3.28 | hát bài có chàng trai viết lên cây của phan mạnh quỳnh | 1/12 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 482,6 | 507,6 | 2 750,8 | 4 741,7 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Đang mở bài Có Chàng Trai Viết Lên Cây. {"state": "playing", "title": "Có Chàng Trai Viết Lên Cây", "artist": "Phan Mạnh Quỳnh", "audio_url": true} | Đạt |
| `32_v2_thuy_dung.wav` | Thùy Dung | 2.48 | hát bài có chàng trai viết lên cây của phan mạnh quỳnh | 1/12 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 498,0 | 440,5 | 11,0 | 1 950,1 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Đang mở bài Có Chàng Trai Viết Lên Cây. {"state": "playing", "title": "Có Chàng Trai Viết Lên Cây", "artist": "Phan Mạnh Quỳnh", "audio_url": true} | Đạt |
| `32_v2_thuy_dung.mp3` | Thùy Dung | 2.48 | pháp bài có chàng trai viết đen cây của phan mạnh quỳnh | 2/12 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 687,5 | 577,1 | 1 343,4 | 2 608,9 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Mình chưa chọn được bản phù hợp. Bạn nói thêm tên ca sĩ hoặc một đoạn tên bài nhé. {"state": "error", "title": "Chàng Trai Viết Đen Cây", "artist": "", "audio_url": false} | Đúng action, sai hoặc thiếu kết quả |
| `33_v1_duc_tri.wav` | Đức Trí | 1.04 | tất bại hát | 2/3 | Groq / Tier 1: Validated Local | 497,2 | 0,1 | 0,4 | 498,5 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Đang gửi yêu cầu dừng nhạc. {"state": "stopped", "title": "", "artist": "", "audio_url": false} | Đạt |
| `33_v1_duc_tri.mp3` | Đức Trí | 1.04 | tắt bài hát | 0/3 | Groq / Tier 1: Validated Local | 495,5 | 0,2 | 0,7 | 497,7 | PLAY_MEDIA → PLAY_MEDIA | PLAY_MEDIA · Đang gửi yêu cầu dừng nhạc. {"state": "stopped", "title": "", "artist": "", "audio_url": false} | Đạt |
| `34_v1_adam.wav` | Adam | 1.20 | bật đèn nhà bếp | 0/4 | Groq / Tier 1: Validated Local | 551,7 | 0,2 | 1,6 | 554,4 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Đèn nhà bếp", "status": "ON"}]} | Đạt |
| `34_v1_adam.mp3` | Adam | 1.20 | bật đèn nhà bếp | 0/4 | Groq / Tier 1: Validated Local | 557,1 | 0,1 | 0,7 | 558,5 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Đèn nhà bếp", "status": "ON"}]} | Đạt |
| `35_v1_thien_minh.wav` | Thiện Minh | 0.64 | tắt máy lạnh | 0/3 | local / Tier 1: Validated Local | 1 135,5 | 1,4 | 4,8 | 1 142,4 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Điều hòa", "status": "OFF"}]} | Đạt |
| `35_v1_thien_minh.mp3` | Thiện Minh | 0.64 | tắt máy lạnh | 0/3 | local / Tier 1: Validated Local | 1 073,5 | 0,1 | 5,0 | 1 079,4 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Điều hòa", "status": "OFF"}]} | Đạt |
| `35_v2_thien_tam_duc.wav` | Thiền Tâm Đức | 1.20 | tắt máy lạnh. | 0/3 | Groq / Tier 1: Validated Local | 512,5 | 0,1 | 0,8 | 514,1 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Điều hòa", "status": "OFF"}]} | Đạt |
| `35_v2_thien_tam_duc.mp3` | Thiền Tâm Đức | 1.20 | tắt máy lạnh | 0/3 | Google / Tier 1: Validated Local | 936,0 | 0,2 | 1,6 | 938,8 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "Điều hòa", "status": "OFF"}]} | Đạt |
| `36_v1_adam.wav` | Adam | 2.08 | nặt điều hòa ở 24 độ c. | 1/7 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 598,9 | 516,8 | 0,8 | 1 117,3 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "điều hòa", "status": "ON", "temperature": 24}]} | Đạt |
| `36_v1_adam.mp3` | Adam | 2.08 | mạch điều hòa ở 24 độ c | 1/7 | Google / Tier 4: Validated Offline | 1 279,3 | 4 447,0 | 0,4 | 5 727,5 | NONE → NONE | NONE · Tôi chưa hiểu rõ yêu cầu khi dịch vụ AI không khả dụng. Bạn nói cụ thể hơn nhé. | Sai action |
| `36_v2_thien_tam_duc.wav` | Thiền Tâm Đức | 2.56 | đặt điều hòa ở 24 độ c | 0/7 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 610,6 | 481,5 | 0,7 | 1 093,6 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "điều hòa", "status": "ON", "temperature": 24}]} | Đạt |
| `36_v2_thien_tam_duc.mp3` | Thiền Tâm Đức | 2.56 | đặt điều hòa ở 24 độ c | 0/7 | Google / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 1 291,4 | 494,7 | 0,8 | 1 787,6 | SMART_HOME → SMART_HOME | SMART_HOME · Đây là mô phỏng trạng thái thiết bị; chưa gửi lệnh đến thiết bị thật. {"status": "simulated", "devices": [{"name": "điều hòa", "status": "ON", "temperature": 24}]} | Đạt |
| `37_v1_my_duyen.wav` | Mỹ Duyên | 1.12 | giảm loa | 0/2 | Groq / Tier 1: Validated Local | 604,8 | 0,2 | 0,8 | 606,8 | SYSTEM → SYSTEM | VOLUME_RESULT · {"volume": 0.4} | Đạt |
| `37_v1_my_duyen.mp3` | Mỹ Duyên | 1.12 | giảm loa | 0/2 | Google / Tier 1: Validated Local | 825,0 | 0,1 | 0,7 | 826,4 | SYSTEM → SYSTEM | VOLUME_RESULT · {"volume": 0.4} | Đạt |
| `37_v2_ngoc_huyen.wav` | Ngọc Huyền | 0.88 | dầm loa | 1/2 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 542,6 | 993,3 | 0,5 | 1 537,2 | NONE → NONE | NONE · Dầm loa là một bộ phận cơ khí thường được lắp đặt trên trần nhà hoặc tường, có chức năng đỡ và cố định các loa âm trần hoặc loa treo tường. Nó giúp định vị loa chính xác, giảm rung động và đảm bảo an toàn cho thiết bị khi sử dụng. | Sai action |
| `37_v2_ngoc_huyen.mp3` | Ngọc Huyền | 0.88 | dầm loa | 1/2 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 417,4 | 437,0 | 0,5 | 855,5 | NONE → NONE | NONE · Dầm loa là một thuật ngữ kỹ thuật dùng để chỉ thanh đỡ hoặc khung đỡ được thiết kế để treo và cố định các loa âm thanh, thường thấy trong các hệ thống âm thanh chuyên nghiệp hoặc sân khấu. | Sai action |
| `38_v1_my_duyen.wav` | Mỹ Duyên | 2.80 | chỉnh âm lượng 45%. | 2/6 | Groq / Tier 1: Validated Local | 637,5 | 0,2 | 0,7 | 639,0 | SYSTEM → SYSTEM | VOLUME_RESULT · {"volume": 0.45} | Đạt |
| `38_v1_my_duyen.mp3` | Mỹ Duyên | 2.80 | chỉnh âm lượng 45%. | 2/6 | Groq / Tier 1: Validated Local | 632,8 | 0,1 | 1,0 | 634,7 | SYSTEM → SYSTEM | VOLUME_RESULT · {"volume": 0.45} | Đạt |
| `38_v2_thanh_binh.wav` | Thanh Bình | 2.72 | chỉnh âm lượng 45%. so sorry. | 2/6 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 616,2 | 430,0 | 0,7 | 1 047,5 | SYSTEM → SYSTEM | VOLUME_RESULT · {"volume": 0.45} | Đạt |
| `38_v2_thanh_binh.mp3` | Thanh Bình | 2.72 | chỉnh âm lượng 45%. so sorry. | 2/6 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 683,1 | 513,2 | 0,8 | 1 197,9 | SYSTEM → SYSTEM | VOLUME_RESULT · {"volume": 0.45} | Đạt |
| `39_v1_thuy_dung.wav` | Thùy Dung | 0.64 | thắt gương | 1/2 | local / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 812,8 | 421,2 | 0,5 | 1 235,2 | NONE → NONE | NONE · Tôi không hiểu ý bạn. Bạn có thể nói rõ hơn được không? | Sai action |
| `39_v1_thuy_dung.mp3` | Thùy Dung | 0.64 | bác ngương | 2/2 | Groq / Tier 2: Groq LPU (qwen/qwen3.8-27b) | 519,3 | 599,6 | 0,5 | 1 120,8 | NONE → NONE | NONE · Chào bác, bác khỏe không ạ? | Sai action |

## 6. Transcript đối chiếu bằng STT cục bộ

| Tệp | Transcript Zipformer | Lỗi token | STT (ms) |
| --- | --- | --- | --- |
| `01_v1_thien_tam_duc.mp3` | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | 107,6 |
| `01_v1_thien_tam_duc.wav` | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | 119,7 |
| `01_v2_doan_trang.mp3` | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | 115,5 |
| `01_v2_doan_trang.wav` | tại sao mặt gương dễ bị mờ sau khi tắm | 0/10 | 142,0 |
| `02_v1_truc_ly.mp3` | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì | 0/13 | 165,1 |
| `02_v1_truc_ly.wav` | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì | 0/13 | 137,9 |
| `02_v2_pham_tuyen.mp3` | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì | 0/13 | 169,9 |
| `02_v2_pham_tuyen.wav` | gợi ý cho tôi một bữa sáng nhanh với trứng và bánh mì | 0/13 | 240,6 |
| `03_v1_pham_tuyen.mp3` | tôi nên chăm cây bạc hà trong phòng như thế nào | 0/11 | 133,2 |
| `03_v1_pham_tuyen.wav` | tôi nên chăm cây bạc hà trong phòng như thế nào | 0/11 | 89,8 |
| `04_v1_quynh_anh.mp3` | bạn xem giờ nhé | 0/4 | 70,1 |
| `04_v1_quynh_anh.wav` | bạn xem giờ nhé | 0/4 | 69,9 |
| `05_v1_adam.mp3` | hãy xem giờ giúp tôi | 0/5 | 58,6 |
| `05_v1_adam.wav` | hãy xem giờ giúp tôi | 0/5 | 50,6 |
| `06_v1_thien_minh.mp3` | đồng hồ của hương đang chỉ mấy giờ vậy | 1/9 | 103,9 |
| `06_v1_thien_minh.wav` | đồng hồ của hương đang chỉ mấy giờ vậy | 1/9 | 99,1 |
| `06_v2_ngoc_huyen.mp3` | đồng hồ của gương đang chỉ mấy giờ vậy | 0/9 | 121,3 |
| `06_v2_ngoc_huyen.wav` | đồng hồ của gương đang chỉ mấy giờ vậy | 0/9 | 109,2 |
| `07_v1_minh_triet.mp3` | hôm qua là ngày mấy | 0/5 | 126,2 |
| `07_v1_minh_triet.wav` | hôm qua là ngày mấy | 0/5 | 96,7 |
| `08_v1_thuc_doan.mp3` | ngày hai mươi chín tháng hai năm hai ngàn không trăm hai mươi tám là thứ mấy | 11/9 | 209,6 |
| `08_v1_thuc_doan.wav` | ngày hai mươi chín tháng hai năm hai ngàn không trăm hai mươi tám là thứ mấy | 11/9 | 176,4 |
| `08_v2_quoc_tuan.mp3` | ngày hai mươi chín tháng hai năm hai nghìn không trăm hai tám là thứ mấy | 10/9 | 214,4 |
| `08_v2_quoc_tuan.wav` | ngày hai mươi chín tháng hai năm hai nghìn không trăm hai tám là thứ mấy | 10/9 | 157,6 |
| `09_v1_thuc_doan.mp3` | thứ bảy tuần sau là ngày bao nhiêu | 0/8 | 149,4 |
| `09_v1_thuc_doan.wav` | thứ bảy tuần sau là ngày bao nhiêu | 0/8 | 92,5 |
| `10_v1_thai_son.mp3` | còn còn bao nhiêu ngày nữa đến tết trung thu | 3/8 | 111,6 |
| `10_v1_thai_son.wav` | còn còn bao nhiêu ngày nữa đến tết trung thu | 3/8 | 71,5 |
| `11_v1_ngoc_linh.mp3` | còn còn bao nhiêu ngày nữa đến ngày quốc tế lao động | 3/10 | 128,3 |
| `11_v1_ngoc_linh.wav` | còn còn bao nhiêu ngày nữa đến ngày quốc tế lao động | 3/10 | 91,5 |
| `12_v1_minh_triet.mp3` | mình còn phải đợi bao lâu mới tới vụ tổ hùng vương | 1/12 | 150,9 |
| `12_v1_minh_triet.wav` | mình còn phải đợi bao lâu mới tới vụ tổ hùng vương | 1/12 | 169,7 |
| `12_v2_my_duyen.mp3` | mình còn phải đợi bao lâu mới tới dỗ tổ hùng vương | 1/12 | 180,5 |
| `12_v2_my_duyen.wav` | mình còn phải đợi bao lâu mới tới dỗ tổ hùng vương | 1/12 | 142,8 |
| `13_v1_thien_minh.mp3` | xem thời khóa biểu thứ sáu | 0/6 | 82,4 |
| `13_v1_thien_minh.wav` | xem thời khóa biểu thứ sáu | 0/6 | 60,9 |
| `14_v1_thuc_doan.mp3` | lịch làm việc ngày mốt | 0/5 | 54,0 |
| `14_v1_thuc_doan.wav` | lịch làm việc ngày mốt | 0/5 | 87,5 |
| `14_v2_pham_tuyen.mp3` | lịch làm việc ngày mốt | 0/5 | 97,4 |
| `14_v2_pham_tuyen.wav` | lịch làm việc ngày mốt | 0/5 | 65,8 |
| `15_v1_quynh_anh.mp3` | sáng mai tôi có lịch gì cần chuẩn bị không | 0/10 | 89,9 |
| `15_v1_quynh_anh.wav` | sáng mai tôi có lịch gì cần chuẩn bị không | 0/10 | 125,2 |
| `16_v1_quoc_tuan.mp3` | tải lại lịch làm việc | 0/5 | 75,2 |
| `16_v1_quoc_tuan.wav` | tải lại lịch làm việc | 0/5 | 154,5 |
| `17_v1_kim_thanh.mp3` | làm mới lại thời khóa biểu | 0/6 | 90,7 |
| `17_v1_kim_thanh.wav` | làm mới lại thời khóa biểu | 0/6 | 103,0 |
| `18_v1_quoc_tuan.mp3` | lịch trên gương có vẻ cũ lấy bản mới từ máy chủ giúp tôi | 0/14 | 167,7 |
| `18_v1_quoc_tuan.wav` | lịch trên gương có vẻ cũ lấy bản mới từ máy chủ giúp tôi | 0/14 | 125,2 |
| `18_v2_mai_anh.mp3` | lịch trên gương có vẻ cũ lấy bản mới từ máy chủ giúp tôi | 0/14 | 125,7 |
| `18_v2_mai_anh.wav` | lịch trên gương có vẻ cũ lấy bản mới từ máy chủ giúp tôi | 0/14 | 203,7 |
| `19_v1_minh_duc.mp3` | thời tiết ở đà lạt ngày mốt | 0/7 | 101,3 |
| `19_v1_minh_duc.wav` | thời tiết ở đà lạt ngày mốt | 0/7 | 84,4 |
| `19_v2_thuc_doan.mp3` | thời tiết ở đà lạt ngày mốt | 0/7 | 100,7 |
| `19_v2_thuc_doan.wav` | thời tiết ở đà lạt ngày mốt | 0/7 | 79,0 |
| `20_v1_ngoc_linh.mp3` | nhiệt độ ở sa pa | 0/5 | 63,4 |
| `20_v1_ngoc_linh.wav` | nhiệt độ ở sa pa | 0/5 | 52,2 |
| `20_v2_minh_triet.mp3` | nhiệt độ ở sapa | 2/5 | 79,7 |
| `20_v2_minh_triet.wav` | nhiệt độ ở sapa | 2/5 | 77,9 |
| `21_v1_minh_triet.mp3` | tối mai ở singapore có cần mang ô không | 0/9 | 119,6 |
| `21_v1_minh_triet.wav` | tối mai ở singapore có cần mang ô không | 0/9 | 95,0 |
| `22_v1_ngoc_linh.mp3` | tìm ảnh về kiến trúc chùa một cột | 0/8 | 103,7 |
| `22_v1_ngoc_linh.wav` | tìm ảnh về kiến trúc chùa một cột | 0/8 | 183,9 |
| `23_v1_thien_minh.mp3` | cho tôi xem ảnh chìm bói cá | 1/7 | 126,1 |
| `23_v1_thien_minh.wav` | cho tôi xem ảnh chìm bói cá | 1/7 | 101,6 |
| `23_v2_thuy_dung.mp3` | cho tôi xem ảnh chim bói cá | 0/7 | 87,6 |
| `23_v2_thuy_dung.wav` | cho tôi xem ảnh chim bói cá | 0/7 | 111,2 |
| `24_v1_ngoc_huyen.mp3` | quét camera | 0/2 | 71,1 |
| `24_v1_ngoc_huyen.wav` | quét camera | 0/2 | 56,3 |
| `25_v1_ngoc_huyen.mp3` | bật máy ảnh | 0/3 | 82,3 |
| `25_v1_ngoc_huyen.wav` | bật máy ảnh | 0/3 | 71,9 |
| `26_v1_mai_anh.mp3` | chụp hình | 0/2 | 65,9 |
| `26_v1_mai_anh.wav` | chụp hình | 0/2 | 66,5 |
| `26_v2_minh_duc.mp3` | chụp hình | 0/2 | 47,4 |
| `26_v2_minh_duc.wav` | chụp hình | 0/2 | 39,5 |
| `27_v1_duc_tri.mp3` | tôi muốn chụp một tấm ảnh làm kỷ niệm | 0/9 | 125,9 |
| `27_v1_duc_tri.wav` | tôi muốn chụp một tấm ảnh làm kỷ niệm | 0/9 | 89,2 |
| `28_v1_my_duyen.mp3` | hủy soi gương | 0/3 | 85,4 |
| `28_v1_my_duyen.wav` | hủy soi gương | 0/3 | 75,6 |
| `29_v1_kim_thanh.mp3` | các máy ảnh | 1/3 | 69,2 |
| `29_v1_kim_thanh.wav` | tắt máy ảnh | 0/3 | 60,1 |
| `30_v1_pham_tuyen.mp3` | thôi để lúc khác chụp nhé | 0/6 | 87,3 |
| `30_v1_pham_tuyen.wav` | thôi để lúc khác chụp nhé | 0/6 | 97,7 |
| `30_v2_duc_tri.mp3` | thôi để lúc khác chụp nhé | 0/6 | 135,9 |
| `30_v2_duc_tri.wav` | thôi để lúc khác chụp nhé | 0/6 | 78,8 |
| `31_v1_mai_anh.mp3` | nghe ca khúc một đêm say của thịnh suy | 0/9 | 128,9 |
| `31_v1_mai_anh.wav` | nghe ca khúc một đêm say của thịnh suy | 0/9 | 276,0 |
| `32_v1_thai_son.mp3` | phát bài có chàng trai viết lên cây của phan mạnh quỳnh | 0/12 | 186,2 |
| `32_v1_thai_son.wav` | phát bài có chàng trai viết lên cây của phan mạnh quỳnh | 0/12 | 118,4 |
| `32_v2_thuy_dung.mp3` | có bài có chàng trai viết đơn cây của phan mạnh quỳnh | 2/12 | 122,3 |
| `32_v2_thuy_dung.wav` | có bài có chàng trai viết đơn cây của phan mạnh quỳnh | 2/12 | 85,2 |
| `33_v1_duc_tri.mp3` | tàn | 3/3 | 67,5 |
| `33_v1_duc_tri.wav` | tàn | 3/3 | 64,3 |
| `34_v1_adam.mp3` | bật đèn nhà bếp | 0/4 | 70,4 |
| `34_v1_adam.wav` | bật đèn nhà bếp | 0/4 | 56,2 |
| `35_v1_thien_minh.mp3` | tắt máy lạnh | 0/3 | 84,6 |
| `35_v1_thien_minh.wav` | tắt máy lạnh | 0/3 | 69,2 |
| `35_v2_thien_tam_duc.mp3` | tắt máy lạnh | 0/3 | 75,3 |
| `35_v2_thien_tam_duc.wav` | tắt máy lạnh | 0/3 | 82,6 |
| `36_v1_adam.mp3` | đặt điều hòa ở hai mươi bốn độ c | 3/7 | 83,6 |
| `36_v1_adam.wav` | đặt điều hòa ở hai mươi bốn độ c | 3/7 | 108,8 |
| `36_v2_thien_tam_duc.mp3` | đặt điều hòa ở hai mươi bốn độ c | 3/7 | 138,2 |
| `36_v2_thien_tam_duc.wav` | đặt điều hòa ở hai mươi bốn độ c | 3/7 | 89,9 |
| `37_v1_my_duyen.mp3` | giảm loa | 0/2 | 50,4 |
| `37_v1_my_duyen.wav` | giảm loa | 0/2 | 81,9 |
| `37_v2_ngoc_huyen.mp3` | giảm loa | 0/2 | 51,0 |
| `37_v2_ngoc_huyen.wav` | giảm loa | 0/2 | 58,8 |
| `38_v1_my_duyen.mp3` | chỉnh âm lượng bốn mươi lăm phần trăm | 3/6 | 163,8 |
| `38_v1_my_duyen.wav` | chỉnh âm lượng bốn mươi lăm phần trăm | 3/6 | 159,0 |
| `38_v2_thanh_binh.mp3` | chỉnh âm lượng bốn mươi lăm phần trăm soft | 4/6 | 130,1 |
| `38_v2_thanh_binh.wav` | chỉnh âm lượng bốn mươi lăm phần trăm soft | 4/6 | 134,0 |
| `39_v1_thuy_dung.mp3` | thắt gương | 1/2 | 43,5 |
| `39_v1_thuy_dung.wav` | thắt gương | 1/2 | 77,0 |
