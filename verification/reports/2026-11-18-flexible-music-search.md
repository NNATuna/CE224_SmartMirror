# Nới cách tìm và chọn nhạc

Ngày: **18/11/2026**. Tiếp nối sửa alias MTP; cập nhật theo yêu cầu tìm nhạc
dễ hơn, thay cho việc yêu cầu tên bài/nghệ sĩ trùng hoàn toàn.

**Bổ sung sau bản này:** tên kênh xác minh chỉ được dùng khi chưa có nghệ sĩ
trong tiêu đề, tránh nhầm kênh hãng đĩa thành ca sĩ. Xem
[báo cáo B Ray/kênh phát hành](2026-11-18-bray-publisher-metadata-fix.md).

## Hành vi mới

- Xếp hạng ứng viên: tên chính xác được ưu tiên trước tên có lỗi gõ nhẹ hoặc
  tên rút gọn. Bỏ dấu, hoa/thường, khác biệt dấu câu/khoảng trắng được chuẩn hóa.
- Chấp nhận một lỗi gõ ở từ dài hoặc đảo hai ký tự liền nhau; giữ phân biệt các
  từ ngắn như `này`/`ấy`, `anh`/`em`. Không dùng tỷ lệ ký tự chung để đổi cả từ.
- Cho phép đoạn tên bài đủ thông tin, kể cả bỏ một số từ ở giữa. Ví dụ
  `Nơi này` có thể chọn `Nơi Này Có Anh` khi không có ứng viên cạnh tranh gần ngang.
  Đoạn ba từ có thể dùng cho tên dài hơn; tên quá ngắn không tự chọn tùy tiện.
- Nghệ sĩ có thể dùng tên ngắn rõ ràng (`Đen` → `Đen Vâu`), khác khoảng trắng
  (`Justa Tee`/`JustaTee`) hoặc một thành viên trong metadata hát chung.
  Nhận tiền tố `ca sĩ`, `nhóm nhạc` và các alias MTP đã sửa trước đó.
- Metadata artist dạng danh sách được hỗ trợ. Có thể dùng tên kênh đã xác minh
  hoặc kênh `- Topic` khi thiếu trường artist. Kênh thường chưa xác minh không
  được tự gán thành nghệ sĩ.
- Bản local khớp tên đầy đủ hoặc lỗi gõ nhẹ nhưng thiếu ca sĩ được phép mở,
  kèm thông báo **“chưa xác nhận được nghệ sĩ”**. Giữ trường artist rỗng để widget
  hiển thị chưa rõ; không sao chép ca sĩ yêu cầu vào metadata.
  Nếu file có metadata nghệ sĩ khác với yêu cầu thì vẫn bị loại.
- Khi nhiều bài khác nhau có mức khớp gần ngang, trả lời yêu cầu nói thêm thông
  tin. Tên bài hiển thị luôn lấy từ nguồn đã chọn, giúp người dùng kiểm tra lựa chọn.

## Phiên bản và tìm online

Lyrics/subtitles/Official/Audio/Visualizer là nhãn trình bày. Remix/Cover/Live/
Karaoke/Acoustic và các phiên bản tương tự vẫn tham gia so khớp. Có thể tìm bản
remix mang tên DJ riêng khi yêu cầu remix; không bỏ nhãn đó để coi là bản gốc.
Metadata video gốc được giữ trong cache để không mất thông tin phiên bản khi
provider có trường `track` chỉ chứa tên bài cơ bản.

Tìm online chuyển từ lấy đầy đủ nguồn của 5 kết quả sang:

1. Lấy metadata gọn của tối đa **10 kết quả**.
2. Xếp hạng và chọn ứng viên phù hợp.
3. Chỉ lấy URL audio cho video đã chọn; kiểm tra lại ID và metadata sau bước này.

Giữ budget tìm nguồn 12 giây. Tăng số ứng viên không tăng thành 10 lượt lấy
nguồn audio đầy đủ. Mất mạng, nguồn phát hỏng hoặc các yêu cầu còn mơ hồ vẫn có
thể thất bại; thuật toán xếp hạng không phải mô hình độ tin cậy được hiệu chuẩn.

File thiếu metadata có thể chứa nghệ sĩ/phiên bản chưa biết; thông báo trên UI
phản ánh giới hạn đó. Không đổi tên hoặc ghi metadata suy đoán vào file người dùng.

## Kiểm chứng

- **29 kiểm thử chọn nhạc đạt**, gồm 14 ca mới so với bản sửa MTP và cập nhật
  các ca cũ theo chính sách mới cho local thiếu nghệ sĩ/tìm online hai bước.
- Toàn bộ **172 kiểm thử backend đạt** trong cả `.MMenv` và venv core cài sạch.
- Kiểm tra AST 4 file Python thay đổi và `git diff --check` đạt. Không thêm dependency.
- Đọc thư viện thực: yêu cầu tên đầy đủ `Nơi này có anh` + `Sơn Tùng MTP` chọn
  được `NƠI NÀY CÓ ANH.m4a`, giữ artist rỗng và trả thông báo chưa xác nhận.
- Kiểm tra YouTube thực với tên rút gọn `Nơi này` + `Sơn Tùng MTP`: chọn được
  video `FN7ALfpGxiI`, tên `NƠI NÀY CÓ ANH`, nghệ sĩ `Sơn Tùng M-TP`, có URL
  audio; lượt này mất khoảng **3,37 giây**. Đây là một mẫu mạng thực, không phải
  phép đo so sánh trước/sau có kiểm soát hoặc cam kết độ trễ.
- Không phát loa, mở micro, restart backend, commit hoặc push.

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -p test_music_selection.py -v
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
```

Log local: `/tmp/music-flexible-before.log`, `/tmp/music-flexible-target-final.log`,
`/tmp/music-flexible-backend-final.log`, `/tmp/music-flexible-core-final.log`.
Khởi động lại backend để nạp cách chọn nhạc mới.
