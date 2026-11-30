# Phạm vi, yêu cầu và chức năng của gương thông minh

**Ngày lập báo cáo** 26/11/2026

Hệ thống gương thông minh tiếp nhận lời nói hoặc câu lệnh văn bản bằng tiếng Việt, xác định yêu cầu và trả kết quả qua giao diện MagicMirror hoặc giọng đọc. Các chức năng chính gồm trợ lý hỏi đáp, tra cứu thời gian và lịch cá nhân, thời tiết, tìm ảnh, nhận diện vật thể, chụp ảnh, phát nhạc và điều khiển hệ thống. Kết quả của các chức năng tích hợp phụ thuộc vào nguồn dữ liệu, thiết bị và dịch vụ được cấu hình.

## 1. Phạm vi ngữ cảnh hệ thống có thể nhận dạng

Hệ thống nhận dạng ở ba mức. Bộ nhận dạng giọng nói (STT) chuyển âm thanh thành văn bản. Bộ phân tích ngôn ngữ tự nhiên (NLU) xác định người dùng muốn biết gì hoặc muốn gương làm gì. Backend kiểm tra tham số, thực hiện hành động rồi trả kết quả. Vì vậy, một câu có thể được nhận dạng đúng về mặt ngôn ngữ nhưng vẫn thiếu dữ liệu để thực hiện, chẳng hạn câu hỏi về lịch khi chưa kết nối nguồn lịch. [Điều phối hội thoại](../backend/controllers/conversation_controller.py), [Phân tích ý định](../backend/ai/intent_policy.py)

| Ngữ cảnh | Thông tin hệ thống sử dụng | Giới hạn nhận dạng và thực hiện |
| --- | --- | --- |
| Gọi gương và ra lệnh | Từ khóa đánh thức “Hey Mirror”, âm thanh ở micro và transcript tiếng Việt. Chế độ console cho phép nhập câu trực tiếp. | Giới hạn thu một câu mặc định là 15 giây. Giọng địa phương, tiếng ồn và tên riêng có thể làm transcript sai. Độ chính xác quan sát trên bộ câu mẫu áp dụng cho điều kiện đo của bộ đó. |
| Hội thoại và kiến thức chung | Nội dung câu hỏi, chủ đề và loại thông tin cần trả lời như định nghĩa, nguyên nhân hoặc so sánh. Mẫu rõ chạy cục bộ, câu mở đi qua router cloud. | Hỏi đáp mở phụ thuộc vào phản hồi của Groq hoặc Gemini. Câu hỏi cần số liệu tức thời chỉ có căn cứ khi backend lấy được dữ liệu từ nguồn tương ứng. |
| Giờ, ngày và ngày lễ | Đồng hồ của Pi, múi giờ cấu hình, biểu thức thời gian trong câu và bảng ngày lễ. | Bảng ngày lễ âm lịch có dữ liệu theo năm từ 2025 đến 2030 cho Tết Nguyên Đán, Giỗ Tổ Hùng Vương và Trung Thu. Khi thiếu năm được hỏi, gương thông báo thiếu dữ liệu. |
| Lịch cá nhân | Ngày cần xem và dữ liệu iCalendar hoặc bản sao lịch từ Dashboard. | Kết quả giới hạn ở dữ liệu lịch đã được cấp hoặc đồng bộ. Với cache cũ, hệ thống báo trạng thái dữ liệu để người dùng biết thời điểm cập nhật. |
| Thời tiết | Địa điểm, ngày cần xem và dữ liệu Open-Meteo. Khi câu hỏi bỏ trống địa điểm, gương dùng TP. Hồ Chí Minh. | Địa danh phải xác định được tọa độ và ngày được hỏi phải có trong dữ liệu trả về. Với cấu hình hiện tại, câu “Thời tiết hôm qua” có thể báo thiếu dữ liệu vì truy vấn dự báo mặc định không lấy ngày đã qua. |
| Câu nối tiếp | Router lưu ý định gần nhất thuộc nhóm nhạc, thời tiết, lịch hoặc ngày tháng. Ví dụ sau khi hỏi thời tiết Hà Nội, “Ngày mai thì sao?” giữ Hà Nội và đổi ngày. | Ngữ cảnh dùng cho các mẫu nối tiếp được hỗ trợ. Router hiện chọn một mã `action` cho mỗi câu, nên câu ghép chứa nhiều yêu cầu độc lập cần được thử riêng khi nghiệm thu. |
| Chụp ảnh và Vision | Phiên camera đang mở, khung ảnh, thao tác bằng giọng nói hoặc bàn tay xòe khi bật nhận cử chỉ. | Vision dựa trên một khung hình và trả nhãn theo kết quả phân tích. Chất lượng phụ thuộc vào camera, góc nhìn, vật thể trong khung và khả năng truy cập Gemini. |
| Nhạc, màn hình và thiết bị | Tên bài hoặc nghệ sĩ, thiết bị, trạng thái mong muốn và kết quả phản hồi từ trình phát hoặc bộ điều khiển. | Tác vụ thực tế phụ thuộc vào nguồn nhạc và thiết bị được cấu hình. Smart Home mặc định trả trạng thái mô phỏng. Lệnh “Dừng nhạc” và “Tắt nhạc” dừng trình phát trên gương. |

Nguồn đối chiếu cho phạm vi nhận dạng gồm [cấu hình mẫu](../backend/.env.example), [luật NLU](../backend/ai/intent_policy.py), [ngữ cảnh nối tiếp](../backend/ai/gemini_router.py), [bảng ngày lễ](../backend/services/holiday_service.py), [dịch vụ thời tiết](../backend/services/weather_service.py) và ca hồi quy nhạc MEDIA-09 trong `TestCases.md`.

### Nhận biết mục đích trong cùng một chủ đề

Cùng một tên ngày lễ có thể xuất hiện trong nhiều loại câu hỏi. Hệ thống cần dựa vào thông tin người dùng yêu cầu để chọn cách xử lý.

| Câu hỏi | Mục đích | Kết quả cần trả |
| --- | --- | --- |
| “Ngày Phụ nữ Việt Nam là gì?” | Hỏi về khái niệm | Giải thích ý nghĩa của ngày lễ, có thể kèm ngày 20/10 hằng năm. |
| “Ngày Phụ nữ Việt Nam là ngày nào?” | Hỏi ngày diễn ra | Trả ngày 20/10 từ bảng ngày lễ. |
| “Còn bao nhiêu ngày nữa đến Ngày Phụ nữ Việt Nam?” | Hỏi khoảng thời gian còn lại | Tính số ngày đến lần 20/10 sắp tới theo đồng hồ của gương. |

Cách phân biệt này cũng áp dụng cho “Thời tiết là gì?” và “Thời tiết ở Hà Nội ngày mai?”. Câu thứ nhất yêu cầu giải thích. Câu thứ hai cung cấp địa điểm và ngày để lấy dự báo. [Luật NLU](../backend/ai/intent_policy.py), [Dịch vụ ngày lễ](../backend/services/holiday_service.py)

## 2. Cụ thể hóa yêu cầu của hệ thống

Mỗi yêu cầu dưới đây mô tả câu lệnh hoặc điều kiện đầu vào, kết quả cần quan sát và ca kiểm thử tương ứng. Các ca kiểm thử dùng để đối chiếu hành vi của hệ thống trong điều kiện triển khai cụ thể. Bộ ca kiểm thử được tham chiếu trong `TestCases.md`.

### Yêu cầu chức năng

| Mã | Yêu cầu | Tiêu chí kiểm tra | Ca kiểm thử |
| --- | --- | --- | --- |
| YC-01 | Kích hoạt và tiếp nhận lệnh | Khi nghe “Hey Mirror”, gương chuyển sang lắng nghe. Sau thời gian chờ, gương trở lại trạng thái nghỉ nếu người dùng im lặng. | `START-01`, `START-04` |
| YC-02 | Trả lời hội thoại và câu hỏi kiến thức | Với câu hỏi khái niệm, router trả `NONE` kèm phần giải thích. Backend hiển thị nội dung và gửi sang TTS khi bật giọng đọc. | `KNOW-01`, `HOL-01` |
| YC-03 | Báo giờ và ngày | `GET_TIME` trả giờ và phút theo múi giờ của gương. `GET_DATE` trả thứ hoặc ngày được hỏi. Ngày lịch không hợp lệ phải dẫn đến thông báo phù hợp. | `TIME-01`, `TIME-07`, `TIME-13` |
| YC-04 | Tra ngày lễ và tính thời gian còn lại | Câu hỏi ngày lễ dùng `GET_DATE` với `holiday_id`. Câu hỏi còn bao lâu dùng `COUNTDOWN_HOLIDAY`. Cả hai tra chung một bảng. Với câu đếm đến mốc sắp tới, số ngày bằng ngày đích trừ ngày hiện tại. | `HOL-04`, `HOL-06`, `HOL-11`, `HOL-24` |
| YC-05 | Tra điều kiện thời tiết và dự báo | `SHOW_WEATHER` phải xác định đúng địa điểm và ngày. Khi có số liệu, phản hồi đọc nhiệt độ, độ ẩm hoặc dữ liệu dự báo tương ứng. Khi thiếu dữ liệu, gương báo trạng thái truy vấn. | `WEA-02`, `WEA-14`, `FAIL-03` |
| YC-06 | Xem và làm mới lịch cá nhân | `GET_CALENDAR` hiển thị sự kiện của ngày được hỏi. `REFRESH_CALENDAR` yêu cầu kiểm tra bản lịch trên Dashboard và xác nhận sau khi trao đổi thành công. Lỗi đồng bộ giữ lại bản lịch lưu nếu có. | `CAL-01`, `CAL-13`, `CAL-17`, `FAIL-05` |
| YC-07 | Tìm ảnh web | `SEARCH` với `target=web_image` giữ dấu tiếng Việt trong từ khóa trích xuất và hiển thị ảnh đúng chủ đề nếu có URL phù hợp. | `IMG-01`, `IMG-02`, `IMG-03` |
| YC-08 | Nhận diện vật thể qua camera | `SEARCH` với `target=camera` lấy khung hình rồi trả `VISION_RESULT`. Ca thử với cốc mẫu đạt khi có nhãn phù hợp với vật trong ảnh. | `IMG-11`, `FAIL-06` |
| YC-09 | Chụp ảnh, hủy và mở ảnh qua QR | `TAKE_PHOTO` mở xem trước. Lệnh chụp hoặc cử chỉ được xác nhận bắt đầu đếm ngược. Backend chỉ xác nhận thành công sau khi lưu JPEG. `CANCEL_PHOTO` đóng phiên đang hoạt động. QR phải mở đúng ảnh của phiên. | `PHOTO-01`, `PHOTO-05`, `PHOTO-08`, `PHOTO-13`, `PHOTO-16` |
| YC-10 | Phát và dừng nhạc | `PLAY_MEDIA` lấy tên bài hoặc nghệ sĩ khi có, chọn nguồn và gửi lệnh cho trình phát. Backend lấy trạng thái từ `mpv` và gửi cho giao diện. | `MEDIA-04`, `MEDIA-05`, `MEDIA-08` |
| YC-11 | Điều khiển màn hình và âm lượng | `SYSTEM` nhận trạng thái màn hình, mức âm lượng hoặc độ thay đổi âm lượng. Với âm lượng 35%, kết quả đọc lại cần xấp xỉ 35%. | `SYS-01`, `SYS-02`, `SYS-07` |
| YC-12 | Điều khiển thiết bị nhà thông minh | `SMART_HOME` xác định đúng thiết bị và trạng thái. Chế độ mô phỏng phải ghi rõ trạng thái mô phỏng. Adapter HTTP phải đọc lại trạng thái để xác nhận. Câu phủ định giữ nguyên trạng thái thiết bị. | `HOME-01`, `HOME-12`, `FAIL-11` |
| YC-13 | Kể chuyện và ngắt lời | Khi dịch vụ khả dụng, văn bản truyện xuất hiện từng đoạn và phiên phát sinh trạng thái kết thúc. Người dùng có thể ngắt giọng đọc qua giao diện hoặc từ khóa đánh thức. | `STORY-01`, `STORY-07`, `STORY-08` |

### Yêu cầu vận hành và tiêu chí nghiệm thu

- **Kiểm tra đầu vào trước khi thực hiện.** Backend chấp nhận action và tham số hợp lệ. Với `SYSTEM`, một yêu cầu mang đúng một trong `state`, `volume` hoặc `volume_delta`. Mức âm lượng tuyệt đối thuộc khoảng từ 0 đến 1. Lệnh Smart Home theo HTTP chỉ áp dụng cho thiết bị và trạng thái đã được cấu hình. [Kiểm tra ý định](../backend/ai/intent_policy.py), [Adapter Smart Home](../backend/services/smart_home.py)
- **Giới hạn thời gian xử lý.** Cấu hình mẫu cấp 10 giây cho STT, 8 giây cho NLU, 45 giây cho một yêu cầu thông thường và 180 giây cho luồng kể chuyện. Các giá trị này là ngân sách xử lý theo cấu hình. Khi nghiệm thu độ trễ, đo riêng từng bước và ghi mốc bắt đầu, mốc kết thúc. [Cấu hình mẫu](../backend/.env.example), [Điều phối yêu cầu](../backend/controllers/conversation_controller.py)
- **Phản hồi đúng khi phụ thuộc lỗi.** Khi API, camera, nguồn lịch hoặc thiết bị lỗi, gương phải trả trạng thái đủ rõ để người dùng phân biệt lỗi tác vụ với kết quả thành công. Ví dụ lịch đã lưu có thể mang `stale`, còn Vision thiếu kết quả có thể mang `unavailable`. [Dịch vụ lịch](../backend/services/calendar_service.py), [Dịch vụ camera và Vision](../backend/services/photo_service.py)
- **Kiểm soát truy cập và tài nguyên.** WebSocket và HTTP mặc định lắng nghe trên máy cục bộ. Khi mở quyền điều khiển từ LAN, backend dùng token và danh sách origin cho phép. Việc chia sẻ ảnh sử dụng đường dẫn có chữ ký theo cấu hình. [Quy tắc truy cập](../backend/transport/access.py), [Quét QR trong mạng nội bộ](../README.md#quét-qr-trong-mạng-nội-bộ)
- **Đối chiếu theo từng giai đoạn.** Ghi lại transcript, mã action, tham số quan trọng và kết quả sau thực thi. Một ca chỉ đạt khi tiêu chí của tác vụ được đáp ứng, chẳng hạn đúng ngày, đúng thiết bị hoặc đúng trạng thái của trình phát. Bộ ca kiểm thử được tham chiếu trong `TestCases.md`.

Số liệu tham chiếu trên Raspberry Pi 5 ngày 25/11/2026 gồm STT cục bộ P50/P95 **74,4/116,5 ms** trên 440 lượt và **420/440** lượt trả đúng phản hồi chức năng trong bộ 22 câu mẫu. Với các lượt đạt, tổng từ WAV có sẵn đến phản hồi WebSocket là **75,3/119,0 ms** ở P50/P95. Mốc tổng đo phần xử lý sau khi đã có đoạn âm thanh. [Kết quả kiểm thử và phương pháp đo](../verification/reports/FinalResult.md)

## 3. Các chức năng gương có thể thực hiện

| Nhóm chức năng | Người dùng có thể thực hiện | Điều kiện hoặc nguồn dữ liệu |
| --- | --- | --- |
| Hiển thị thông tin thường trực | Xem đồng hồ, lịch, thời tiết, tin tức và lời chào trên giao diện MagicMirror. | Phụ thuộc vào module được bật và dữ liệu cung cấp cho từng module. |
| Trợ lý bằng giọng nói | Đánh thức gương, hỏi đáp, nghe đọc phản hồi, kể chuyện cười hoặc nghe kể chuyện theo từng đoạn và ngắt lời. | Cần micro và loa cho tương tác giọng nói. Hỏi đáp mở dùng Groq/Gemini, kể chuyện theo luồng dùng Gemini và tạo giọng mới dùng gTTS khi cache thiếu. |
| Tra cứu thông tin cá nhân và theo ngữ cảnh | Hỏi giờ, hỏi ngày, xem ngày lễ, đếm số ngày còn lại, xem lịch cá nhân, làm mới lịch và hỏi dự báo thời tiết theo địa điểm. | Giờ và ngày lễ hỗ trợ chạy cục bộ. Lịch dùng nguồn đã cấu hình hoặc bản lưu. Thời tiết dùng Open-Meteo. |
| Tìm ảnh và phân tích hình ảnh | Yêu cầu tìm ảnh web, xem thẻ thông tin hoặc đưa vật trước camera để hỏi tên và đặc điểm. | Tìm ảnh dùng nguồn trực tuyến. Vision cần camera hoặc ảnh đầu vào hợp lệ và Gemini khả dụng. |
| Chụp và chia sẻ ảnh | Mở preview, tạo dáng, kích hoạt chụp bằng giọng nói hoặc cử chỉ, hủy phiên, xem ảnh đã lưu và mở ảnh qua QR. | Cần camera và nơi lưu ảnh. Cử chỉ phụ thuộc cấu hình và mô hình nhận dạng bàn tay. R2 là tùy chọn chia sẻ khi được thiết lập. |
| Phát nhạc | Chọn nhạc theo tên bài hoặc nghệ sĩ, phát, đổi bài khi có ngữ cảnh và dừng phát. | Tận dụng kho nhạc cục bộ hoặc nguồn trực tuyến. Backend báo trạng thái phát qua WebSocket. |
| Điều khiển gương và thiết bị | Bật, tắt màn hình, chỉnh âm lượng, điều khiển các thiết bị như đèn, quạt, điều hòa hoặc khóa trong phạm vi cấu hình. | Tác vụ phần cứng cần driver hoặc bộ trộn tương thích. Smart Home chạy mô phỏng theo mặc định và hỗ trợ adapter HTTP khi có thiết bị được cấu hình. |

Nguồn đối chiếu chức năng gồm [cấu hình module mẫu](../frontend/config/config.js.sample), [các action và luồng xử lý](ActionFlows.md), [tài liệu backend](../backend/README.md) và [cách cài đặt và sử dụng](../README.md#cài-đặt-và-sử-dụng).
