# Sửa tìm bài “Nơi này có anh của Sơn Tùng MTP”

Ngày: **18/11/2026**, tiếp nối BM-14 và các nhóm 5–7.

**Cập nhật sau báo cáo này:** chính sách chọn nhạc đã được nới thêm cho tên rút
gọn/lỗi gõ nhẹ và local thiếu ca sĩ có thông báo rõ. Xem
[tìm nhạc linh hoạt](2026-11-18-flexible-music-search.md); phần dưới ghi nhận bản sửa MTP trước đó.

## Nguyên nhân đã kiểm tra

- Router tách đúng câu “mở bài hát Nơi này có anh của Sơn Tùng MTP” thành tên
  bài và nghệ sĩ; lỗi ở bước so khớp nguồn nhạc.
- Alias cũ chỉ nhận `Sơn Tùng M-TP`, chưa nhận `Sơn Tùng MTP`/`M.T.P`.
- Tiêu đề kết quả YouTube thực là
  `NƠI NÀY CÓ ANH | OFFICIAL MUSIC VIDEO | SƠN TÙNG M-TP`.
  Parser cũ chỉ tách một lần nên nhãn OFFICIAL lẫn vào tên nghệ sĩ.
- Thư viện có `NƠI NÀY CÓ ANH.m4a`, nhưng ffprobe không thấy tag title/artist
  và không có sidecar metadata. Tên file đó không đủ để xác nhận nghệ sĩ khi
  yêu cầu chỉ rõ ca sĩ; không tự gán nghệ sĩ theo câu người dùng.

## Thay đổi

`backend/services/music_catalog.py` chuẩn hóa các cách viết MTP/M-TP/M.T.P,
tách các phần tiêu đề và bỏ nhãn trình bày OFFICIAL/Audio/MV, hỗ trợ dấu phân
cách fullwidth. Các nhãn Remix/Cover/Live/Karaoke/Acoustic vẫn được giữ để tránh
chọn nhầm bản gốc. Nghệ sĩ trong metadata phải đồng ý với nghệ sĩ tách từ tiêu đề.

Không đổi file nhạc hoặc thêm metadata suy đoán vào thư viện người dùng.

## Kiểm chứng

- Thêm 5 ca hồi quy: alias, tiêu đề YouTube thực, metadata nghệ sĩ, các phiên bản
  không được bỏ qua và câu nói đi qua router → dispatcher → chọn nhạc local.
  Trước sửa có 9 assertion/subtest lỗi; sau sửa toàn bộ **15 ca chọn nhạc đạt**.
- Hồi quy toàn backend: **158 ca đạt**, không skip.
- AST hai file thay đổi và `git diff --check` đạt.
- Gọi lại `_extract_stream_info` với truy vấn thật và budget 12 giây:
  chọn được ID `FN7ALfpGxiI`, tên `NƠI NÀY CÓ ANH`, nghệ sĩ `SƠN TÙNG M-TP`,
  có URL audio; lượt kiểm tra mất khoảng 10,57 giây. Không in/lưu URL CDN.
  Đây là kết quả của một lượt mạng thực, không phải cam kết độ trễ.
- Chưa phát loa hoặc thử lại STT bằng micro. Chưa restart backend, commit hoặc push.

Lệnh kiểm thử:

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -p test_music_selection.py -v
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
```

Log local: `/tmp/music-mtp-before.log`, `/tmp/music-mtp-after.log`,
`/tmp/music-mtp-regression.log`. Khởi động lại backend để nạp code mới rồi thử lại
câu nói trên. Phát online vẫn cần YouTube và mạng hoạt động.
