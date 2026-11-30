# Bảo toàn source và phân loại thư mục trước khi chuyển repository

Ngày thực hiện: **18/11/2026**.

## 1. Những việc đã chuẩn bị tại máy

- Sửa `.gitignore` để Git nhận source `modules/MMM-StateControl/`, giữ nhạc tải về ngoài source.
- Cho phép `config/basepath.js`, `config/config.js.sample`, `config/custom.css.sample`.
- Cập nhật hai file cấu hình mẫu theo cấu hình giao diện hiện tại đã đọc; không sửa cấu hình đang chạy.
- Thêm `.env.example` với khóa trống để người dùng cấu hình riêng.
- Bỏ qua `.MMenv/`, cache TTS, ảnh chụp, bản ghi thử, cache lịch, cấu hình tài khoản/agent và gói xuất.
- Thêm [scripts/export_source.py](../../scripts/export_source.py) để xuất nội dung hiện tại, bao gồm source chưa commit.
- Giữ model ONNX, tokenizer, source backend/frontend, test scripts và giấy phép trong gói xuất.

**Chưa stage, commit, push, đổi remote hoặc xóa thư mục nào.** Sửa `.gitignore`
chỉ giúp source hiện ra trong danh sách chờ; không đồng nghĩa source đã được commit.

## 2. File đã được Git theo dõi trước đây

`.gitignore` không gỡ file đã có trong index/lịch sử. Kiểm tra ban đầu thấy
31 file đã được theo dõi nhưng thuộc các quy tắc loại trừ hiện tại, gồm cache
TTS, bản ghi/ảnh thử, cache lịch và `js/positions.js` tự sinh.

Đợt này không dùng `git rm --cached`, không sửa index và không viết lại lịch sử.
Script xuất dùng danh sách file trong Git và file chưa theo dõi, sau đó áp dụng
ignore với `--no-index`; vì vậy các file runtime cũ cũng không vào gói chuyển mới.
Giữ `.git/` hiện tại để còn khôi phục lịch sử cũ khi cần.

`g.gitignore` là một file văn bản bình thường, **không được Git tự sử dụng**.
Các quy tắc cache cần thiết trong đó đã được đưa vào `.gitignore` thực sự.

## 3. Gói chuyển sang Git/GitHub mới

Tại thư mục gốc dự án:

```bash
python3 -B scripts/export_source.py
```

Kết quả mặc định: `verification/reports/exports/smart-mirror-source.zip`.
Nếu file đã tồn tại, script yêu cầu chọn tên khác để không ghi đè bản sao trước:

```bash
python3 -B scripts/export_source.py --output verification/reports/exports/smart-mirror-source-v2.zip
```

Gói chứa nội dung working tree, không chỉ HEAD; có `SOURCE_MANIFEST.json` ghi
đường dẫn, loại file, kích thước và SHA-256. Quyền executable và symlink được lưu
trong metadata ZIP; cần trình giải nén hỗ trợ để giữ nguyên trên máy mới.

Gói không chứa `.git/`, `.env`, cấu hình chạy riêng, cache, ảnh chụp, bản ghi thử,
thư viện nhạc tải về, node_modules hoặc virtualenv. Đây là bản source để tạo
repository mới, **không phải bản sao toàn bộ dữ liệu hay môi trường đang chạy**.

Các bước bên dưới chỉ là hướng dẫn cho lần chuyển sau, chưa được thực thi:

1. Giải nén vào một thư mục mới, ngoài dự án hiện tại.
2. Kiểm tra manifest và source tùy biến; giữ `LICENSE.md` và thông tin tác giả upstream.
3. Tạo `.env` từ `.env.example`, `config/config.js` từ `config/config.js.sample`
   và `config/custom.css` từ `config/custom.css.sample`; nhập khóa riêng tại máy.
4. Cài lại dependencies theo dự án, kiểm tra model và chạy kiểm thử. Việc hoàn
   thiện dependencies/lockfile thuộc BM-18, chưa xử lý trong đợt bảo toàn source này.
5. Khi đã chọn URL repository mới và muốn xuất bản, thực hiện trong thư mục mới:

```bash
git init -b main
git status --short
git add .
git commit -m "Import Smart Mirror source"
git remote add origin <URL_REPOSITORY_MOI>
git push -u origin main
```

Thay placeholder bằng URL thực; đây là cách tạo lịch sử mới, không chuyển lịch
sử cũ. Nếu cần giữ lịch sử, phải lập phương án chuyển riêng, vì lịch sử hiện
tại còn chứa dữ liệu runtime đã commit trước đây.

Việc lọc file không kiểm tra mọi chuỗi bí mật trong code. Backend hiện còn URL
lịch cá nhân hardcode trong `calendar_service.py` (BM-21); cần quyết định nguồn
lịch trước khi công khai repo. Không sao chép `.env` hoặc cache lịch vào repo mới.

## 4. Thư mục không cần mang theo như source

Dung lượng là số đo gần đúng bằng `du`, không cộng các dòng thư mục cha và con.
Chưa xóa bất kỳ mục nào dưới đây.

| Thư mục | Dung lượng | Có thể loại khỏi bản source? | Lưu ý trước khi dọn máy |
| --- | --- | --- | --- |
| `node_modules/` | 597 MB | Có | Cài lại từ package manifest/lockfile; xóa sẽ phải cài lại để chạy UI. |
| `.MMenv/` | 1,4 GB | Có | Đây là môi trường script backend đang ưu tiên; giữ trên máy chạy đến khi đã dựng môi trường thay thế. |
| `venv/` | 13 MB | Có | Môi trường thứ hai; runner hiện ưu tiên `.MMenv`, nhưng cần kiểm tra lệnh chạy thủ công trước khi xóa. |
| `**/__pycache__/` | Nhỏ, thay đổi theo lần chạy | Có | Python tự tạo lại; root hiện khoảng 32 KB. |
| `data/tts_cache/` | 7,1 MB | Có | Tạo lại khi có mạng; xóa làm mất các câu đọc đã cache và giảm khả năng TTS offline. |
| `test/records/` | 3,4 MB | Có | Bản ghi/ảnh thử, không phải source; sao lưu riêng nếu còn cần chẩn đoán giọng nói. |
| `screen_shot/` | 2,0 MB | Có | Ảnh người dùng và QR; không phải rác, chỉ xóa khi không cần giữ ảnh. |
| `modules/MMM-StateControl/music/` | 884 MB | Có, trừ `.gitkeep` | Kho nhạc tải về; xóa mất nghe offline. Các file dang dở có thể dọn khi không tải/phát nhạc. |
| `verification/reports/exports/` | Tùy gói xuất | Có | Chứa bản sao ZIP, đã ignore; chuyển gói sang nơi lưu an toàn trước khi dọn. |

Các thư mục trên phần lớn là **dữ liệu hoặc môi trường có thể tái tạo**, không
phải tất cả đều “không quan trọng” đối với máy đang chạy.

## 5. Ít ảnh hưởng tới vận hành, giữ/xóa theo nhu cầu

| Thư mục | Dung lượng | Vai trò và khuyến nghị |
| --- | --- | --- |
| `diagrams/` | 3,8 MB | Sơ đồ và trang xem sơ đồ; không cần cho luồng runtime chính, nên giữ nếu cần tài liệu/thuyết trình. |
| `reports/` | Vài chục KB, chưa tính exports | Nhật ký phân tích và kế hoạch sửa; không cần để chạy gương, nên giữ trong source để theo dõi. |
| `deploy/` | 16 KB | Hiện chỉ có README, các thư mục scripts/systemd chưa có file triển khai; chưa cần khi chạy thủ công, nhưng là nơi dự kiến bổ sung deployment. |
| `.agents/`, `.codex/`, `.aws/` | Hiện 0 byte nội dung theo `du` | Cấu hình công cụ/tài khoản cục bộ, không thuộc runtime gương; đã ignore. Không cần mang sang repo, không tự xóa cấu hình công cụ. |

## 6. Thư mục cần giữ

| Thư mục | Lý do |
| --- | --- |
| `backend/` | Điều phối, AI, voice, hardware, dịch vụ và transport. Chỉ cache lịch và pycache bên trong là dữ liệu sinh ra. |
| `modules/MMM-StateControl/` trừ nhạc | Toàn bộ giao diện tương tác tùy biến; đây chính là source trước đây bị Git bỏ sót. |
| `js/`, `css/`, `defaultmodules/`, `translations/` | Lõi và tài nguyên MagicMirror; không xóa cả thư mục dù một số module chưa bật trong cấu hình. |
| `config/` | Giữ basepath và mẫu cấu hình trong source; file config.js/custom.css đang chạy cần sao lưu riêng nếu có tùy biến thêm. |
| `models/` | Khoảng 30 MB, cần cho wakeword và STT offline; không coi là file thừa. Giữ trong gói hiện tại vì chưa có quy trình tải model thay thế hoàn chỉnh. |
| `test/` trừ recordings/cache | Công cụ thử phần cứng và test hồi quy; cần cho các đợt sửa tiếp theo. |
| `scripts/` | Công cụ xuất source; cần nếu muốn tạo lại gói chuyển repository. |
| `.git/` tại bản dự án cũ | Khoảng 40 MB lịch sử; không mang vào bản source mới nhưng giữ ở bản gốc, không xóa để “dọn rác”. |

Các file lẻ cũng nên giữ gồm `package.json`, `package-lock.json`,
`requirements.txt`, `run_backend.sh`, entry point, `.gitignore`, `.env.example`
và `LICENSE.md`. Các file `test_*.wav` ở root là bản ghi thử, không cần vào source.

## 7. Trạng thái BM-17 sau đợt này

**Đã chuẩn bị local và gói chuyển source; chưa stage/commit/push.** Quy tắc
ignore, cấu hình mẫu và gói xuất đã có thể bảo toàn source hiện tại, nhưng cần
commit vào repository đích ở bước sau mới có bản sao được Git/GitHub lưu giữ.
