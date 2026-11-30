# Sửa yêu cầu “mở nhạc của bray”

Ngày: **18/11/2026**, tiếp nối tìm nhạc linh hoạt của BM-14.

## Nguyên nhân đã tái hiện

- Với văn bản chính xác `mở nhạc của bray`, router trả đúng `PLAY_MEDIA`, tên
  bài rỗng và nghệ sĩ `bray`. So khớp đã nhận cả `bray`, `B Ray`, `B-Ray`.
- Kiểm tra metadata YouTube thực cho `bray audio` thấy nhiều bài đăng trên
  kênh đã xác minh **EvB Records**, trong khi trường artist không có dữ liệu.
- Code cũ dùng tên kênh làm artist trước khi tách tiêu đề. Vì `EvB Records`
  không khớp `bray`, những bài đã ghi B Ray trong tiêu đề vẫn bị loại.

## Bản sửa

Trong `backend/services/music_catalog.py`, thứ tự dùng thông tin là:

1. Artist/artists tường minh trong metadata.
2. Nghệ sĩ tách từ tiêu đề video.
3. Tên kênh đã xác minh/Topic chỉ làm gợi ý khi chưa có nghệ sĩ trong tiêu đề.

Không thêm alias riêng cho EvB Records hoặc gán kênh phát hành thành B Ray.
Metadata artist tường minh mâu thuẫn với tiêu đề vẫn không được tự ghi đè.
Nhận thêm nhãn trình bày viết sai `Oficial`, `Officical` đã gặp trong kết quả
thực, để các nhãn này không làm hỏng việc tách tên bài/nghệ sĩ.

## Kiểm chứng

- Thêm **4 ca hồi quy**: ba cách viết B Ray, kênh phát hành, metadata artist
  tường minh và câu đi qua router → tìm online → lấy nguồn → lệnh phát.
- Trước sửa: 4 assertion/subtest lỗi. Sau sửa: **33 kiểm thử nhạc đạt**.
- Hồi quy toàn bộ backend: **176 ca đạt**, không skip. AST và diff whitespace đạt.
- Gọi thực `_extract_stream_info('bray', title='', artist='bray')` trong budget
  12 giây: chọn được ID `95ahbau-rJk`, tên `Ex's Hate Me`, nghệ sĩ
  `B Ray x Masew (Ft AMEE)`, kênh `EvB Records`, có URL audio. Lượt thử khoảng
  **3,26 giây**, không phải cam kết độ trễ hay cố định bài được chọn cho mọi lượt.
- Không tải/phát nhạc, mở micro, restart backend, commit hoặc push.

```bash
.MMenv/bin/python -B -m unittest discover -s verification/backend -p test_music_selection.py -v
.MMenv/bin/python -B -m unittest discover -s verification/backend -v
```

Log local: `/tmp/music-bray-before.log`, `/tmp/music-bray-after.log`,
`/tmp/music-bray-regression.log`.

Đây là lỗi tìm nguồn đã tái hiện với văn bản đúng. Chưa có log câu thực tế mà
STT nhận từ micro của người dùng, nên chưa kết luận về khả năng tên bị nghe
thành cách viết khác. Backend cần khởi động lại để nạp bản sửa.
