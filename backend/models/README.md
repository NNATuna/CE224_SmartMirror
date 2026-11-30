# Mô hình chạy cục bộ

Backend dùng ba nhóm mô hình dưới đây để xử lý âm thanh và hình ảnh trực tiếp trên thiết bị gương. Tệp mô hình có sẵn trong thư mục này. Môi trường Pi cần các thư viện trong [`requirements-hardware.txt`](../requirements/requirements-hardware.txt).

| Thư mục | Mô hình | Vai trò |
| --- | --- | --- |
| [`wakeword/`](wakeword/) | `hey_mirror.onnx` qua openWakeWord | Dò “Hey Mirror” trên PCM 16 kHz. Một khung 1.280 mẫu tương ứng 80 ms. |
| [`stt/`](stt/) | Zipformer INT8 qua sherpa-onnx, gồm ba tệp ONNX encoder, decoder, joiner và `tokens.txt` | Chuyển câu lệnh tiếng Việt thành văn bản khi chọn `STT_PROVIDER=local` hoặc khi backend rơi về nhánh nhận dạng cục bộ. |
| [`gesture/`](gesture/) | MediaPipe Palm Detection và Hand Landmark ONNX từ OpenCV Zoo | Phát hiện bàn tay và 21 điểm khớp để backend suy ra cử chỉ xòe tay trong luồng chụp ảnh. |

Đặt `WAKEWORD_MODEL_PATH` hoặc `STT_MODEL_DIR` nếu dùng tệp ở vị trí khác. Cấu hình ứng dụng mẫu đặt ngưỡng wake word ở `0.55`. Có thể chỉnh các biến `PHOTO_GESTURE_*` cho luồng cử chỉ. Chạy `.MMenv/bin/python -m backend.preflight` từ thư mục gốc để kiểm tra tệp và runtime.

[Biến cấu hình mẫu](../.env.example) · [Nguồn, checksum và giấy phép MediaPipe](gesture/NOTICE-MEDIAPIPE.md) · [Kết quả kiểm thử giọng nói](../../docs/KetQuaKiemThuGiongNoi.md)
