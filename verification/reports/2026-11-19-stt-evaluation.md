# Đánh giá STT — 19/11/2026

## Kết luận

Zipformer INT8 hiện tại đủ nhanh cho nhận dạng lệnh tiếng Việt trên Raspberry Pi 5.
Chưa có căn cứ để kết luận độ chính xác trong môi trường sử dụng thực tế hoặc cần
thay model. Các vấn đề đã tái hiện ở đầu vào im lặng và hậu xử lý cần được xử lý
trước khi mở rộng sử dụng. Hiện cấu hình ưu tiên cloud, nên hiệu năng local đo ở
đây không đại diện cho độ trễ thường ngày của chế độ `auto`.

## Cấu hình thực tế

- Thiết bị: Raspberry Pi 5 Model B Rev 1.0, aarch64, 4 CPU; Python 3.13.5.
- `STT_PROVIDER=auto`; đã có cấu hình khóa Groq và Gemini. Không gọi cloud trong đợt đánh giá này.
- Local: ba file encoder/decoder/joiner INT8 ONNX, tổng khoảng 28,65 MiB;
  có `tokens.txt` và `bpe.model`. Runtime `sherpa-onnx==1.13.8`;
  `onnxruntime==1.31.0`, `numpy==2.5.4`.
- Nhận dạng local: `OfflineRecognizer.from_transducer`, CPU, 4 luồng,
  `greedy_search`, 16 kHz, 80 chiều đặc trưng.
- Thu âm: mono 16 kHz, block 1.280 mẫu/80 ms, preroll khoảng 480 ms,
  VAD theo RMS, lọc thông cao 80 Hz. Ngưỡng VAD trong `.env`: 0,038;
  gain micro: 1,8. Mặc định đợi im lặng 0,6 giây, giới hạn câu 15 giây.

Nguồn mã: [local_stt.py](../../backend/voice/local_stt.py),
[stt_service.py](../../backend/voice/stt_service.py),
[audio_recorder.py](../../backend/voice/audio_recorder.py).

Luồng `auto` thực tế là **Groq Whisper Large v3 → Google Web Speech → local**.
Gemini chỉ được đưa vào danh sách thử khi `provider == 'gemini'`.
Phần mô tả đầu file và docstring còn mô tả một luồng khác.
Google ở đây là `SpeechRecognition.recognize_google`, không phải tích hợp
Google Cloud Speech-to-Text dùng tài khoản dịch vụ.

`requirements-core.txt` dành cho headless/cloud. Dependency `sherpa-onnx` nằm
trong `requirements-hardware.txt`; cài riêng core chưa cung cấp runtime local.
Model vẫn phải được cung cấp riêng.

## Phép đo trực tiếp

Chạy một lượt trên mỗi WAV khác nhau theo SHA256 trong `test/`, loại mẫu chỉ
chứa wakeword và file trùng nội dung. Nạp riêng mã `LocalSTT` bằng `runpy` để
tách khỏi import thiết bị của package `backend.voice`. Đây là phép đo engine
local, chưa phải toàn bộ backend đang hoạt động. Không thu micro mới hoặc gọi API.

| Chỉ số | Kết quả |
| --- | --- |
| Số WAV khác nhau | 10 |
| Tổng thời lượng | 74,88 giây |
| Tổng thời gian giải mã | 3,511 giây |
| RTF có trọng số: tổng thời gian xử lý / tổng thời lượng | 0,0469 |
| Tốc độ tương ứng | khoảng 21,3 lần thời gian thực |
| Các file ngắn 1,6–9,12 giây | 0,064–0,333 giây/file |
| File dài 36,32 giây | 2,073 giây |
| Khởi tạo local, chưa gồm import Python | 1,862 giây |
| RSS cực đại của tiến trình đo | khoảng 467 MiB |

RSS là đỉnh của cả tiến trình sau các lần suy luận, không phải riêng dung lượng
trọng số hoặc RAM tăng thêm khi tích hợp vào backend. File 36,32 giây vượt giới hạn
thu âm mặc định 15 giây; chỉ dùng để quan sát khả năng xử lý file dài.
Một lượt trên tập nhỏ chưa chứng minh p95 ổn định, hiệu năng khi nóng hoặc khi
Electron/camera/LLM/TTS chạy đồng thời.

Ví dụ kết quả local:

- `test/last_command.wav`, 2 giây: “mở nhạc sơn tùng mtp”, khoảng 80 ms.
- `test/recorded_test.wav`, 2,8 giây: “một hai ba bốn năm sáu bảy”, khoảng 118 ms.

Không có bản chép lời chuẩn đi kèm các WAV này để chấm đúng/sai hoặc tính WER/CER.
Trong phép thử riêng bằng `HybridSTT(provider='local')`, file đếm số thứ hai cho
ra “một hai ba bốn năm sáu bảy năm”. Pipeline hybrid có peak normalization bổ
sung; khác biệt này cho thấy cần đo A/B trên bản ghi có nhãn, chưa đủ để quy kết
nguyên nhân hoặc chấm độ chính xác.

Độ trễ người dùng còn gồm thời gian đợi kết thúc câu, lập lịch và xử lý hội thoại.
RTF thấp không có nghĩa trợ lý trả lời ngay sau khi người dùng ngừng nói.

## Các vấn đề đã xác minh

### Ưu tiên cao: văn bản giả khi không có tiếng nói

Mảng float32 toàn số 0, 16 kHz, qua `HybridSTT(provider='local')`:

| Độ dài | Kết quả |
| --- | --- |
| 0,5 giây | rỗng |
| 1 giây | “đúng” |
| 2 giây, lặp 3 lần | đều trả “và” |
| 3 giây | rỗng |
| 5 giây | rỗng |

`transcribe_samples()` chỉ chặn mảng rỗng; bộ lọc văn bản không loại hai kết quả
này. VAD trong recorder giảm khả năng gửi im lặng thuần vào STT, nhưng không
chứng minh loại được các đoạn nhiễu bị RMS coi là tiếng nói. Kết quả trên là
reproduction tổng hợp, không phải tỷ lệ kích hoạt nhầm ngoài thực tế.

### Ưu tiên cao: bộ lọc loại câu hợp lệ

`clean_transcription()` trả chuỗi rỗng cho cả:

- “mở bài hát im lặng”;
- “tôi không nghe rõ, tăng âm lượng”;
- “mở bài hát hẹn gặp lại các bạn”.

Nguyên nhân là kiểm tra từ khóa bằng phép tìm chuỗi con trên toàn câu. Đây là lỗi
hậu xử lý độc lập với khả năng nhận dạng của model.
Ngoài ra, “dừng” bị đổi thành “hủy”; cần kiểm chứng ý nghĩa theo trạng thái ứng
dụng khi dừng nhạc, hủy chụp ảnh hoặc dừng trả lời.

### Ưu tiên vừa: chưa đo được chất lượng thực tế

`test/test_stt.py` chủ yếu in transcript, latency và RTF; chưa tính WER, CER hoặc
tỷ lệ thực hiện đúng lệnh. `--compare` gọi `auto`, có thể fallback về chính local,
nên nhãn “Cloud STT” chưa đảm bảo một phép so sánh cloud/local thực sự.
Đường local trong comparison cũng không áp dụng hoàn toàn cùng tiền xử lý với hybrid.
Giá trị trả về hiện chỉ là `(text, latency)`, chưa có provider thực sự được dùng,
lý do fallback hoặc điểm tin cậy phục vụ đánh giá.

Một kiểm thử có sẵn về thời gian chờ cloud trước fallback local đã chạy đạt
(`test_stt_total_includes_cloud_wait_before_local_fallback`). Đây là kiểm thử
mock về điều phối, không xác nhận chất lượng âm thanh hay API thật.

### Ưu tiên vừa: định dạng WAV chưa được kiểm tra

Hai hàm `transcribe_wav()` mặc định đọc dữ liệu như PCM int16, không kiểm tra
số kênh/độ rộng mẫu. Đã tái hiện WAV stereo PCM16 dài 1 giây bị chuyển thành
32.000 mẫu 1D ở 16 kHz, tức được xử lý như 2 giây âm thanh xen kẽ hai kênh.
Các WAV hiện có đều mono PCM16 nên chưa gặp lỗi này trong lượt đo.

### Giới hạn thu âm và tài liệu hiệu năng

VAD hiện theo năng lượng, chưa có bằng chứng vận hành ổn định với tiếng TV,
nhạc nền hoặc tiếng vọng. Tài liệu triển khai ghi chưa có AEC; lệnh trực tiếp
trong lúc TTS phát bị khóa, cần wakeword để ngắt.

Các khẳng định “98%”, “~0,1 giây” và “0,3 giây cho 10–12 giây trên Pi” chưa được
chứng minh bằng bộ benchmark của dự án. Các mẫu ngắn đo được khoảng 0,1 giây,
nhưng không thể khái quát cho mọi độ dài hay cloud. Tác giả model công bố
0,3 giây/12 giây trên CPU Hugging Face Basic, không phải phép đo Pi 5.

## Việc nên làm tiếp

1. Giữ Zipformer hiện tại làm ứng viên local; sửa bộ lọc chuỗi con và bổ sung
   kiểm tra có tiếng nói trước khi gửi nhận dạng. Kiểm chứng cả nhiễu nền,
   không chỉ mẫu zero. Chuẩn hóa mono/PCM ở đầu vào file.
2. Lập tập 100–200 câu có nhãn: giọng Bắc/Trung/Nam, khoảng cách 0,5–3 m,
   phòng yên/TV/nhạc, lệnh ngắn, phủ định, số, ngày giờ, tên bài hát và ca sĩ.
   Chấm WER/CER trên transcript trước chuẩn hóa ý định và tỷ lệ đúng intent/entity
   trên kết quả cuối pipeline. Tách dữ liệu chỉnh tham số khỏi tập đánh giá.
3. Ghi provider thực tế, lỗi/fallback và độ trễ từ kết thúc lời nói tới transcript;
   so sánh từng provider trên cùng audio. Đo thêm p50/p95, tỷ lệ rỗng/nhận nhầm,
   CPU/RSS và nhiệt độ khi toàn bộ gương hoạt động. Chưa chọn local-first chỉ
   từ tốc độ của lượt đo nhỏ này.
4. Sau khi có dữ liệu, thử số luồng và `modified_beam_search` cùng hotwords
   cho tên riêng. Sherpa hỗ trợ hotwords của transducer qua phương pháp beam
   này; cần đánh giá lợi ích nhận dạng và chi phí độ trễ trước khi đổi mặc định.

## Nguồn và dữ liệu

- [Kết quả máy đọc được, transcript, cấu hình, checksum model/mã nguồn](2026-11-19-stt-evaluation.json).
- [Model card tác giả](https://huggingface.co/hynt/Zipformer-30M-RNNT-6000h):
  mô tả Zipformer khoảng 30M tham số, dữ liệu huấn luyện khoảng 6.000 giờ;
  benchmark tác giả không thay thế đánh giá trên dự án hoặc xác minh checksum
  các trọng số đang sử dụng với bản upstream.
- [Tài liệu hotwords chính thức của Sherpa](https://k2-fsa.github.io/sherpa/onnx/hotwords/).

Đợt này chỉ thêm báo cáo và dữ liệu đánh giá, không thay đổi mã nguồn hay cấu hình chạy.
