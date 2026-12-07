# TripC Auto-Upload Tool

Bộ công cụ hỗ trợ **tải video TikTok hàng loạt về thư mục `MP4/`**, **tra cứu địa điểm Google Maps + viết mô tả bằng Gemini**, **chọn danh mục/chi tiết qua giao diện desktop** và **tự động đăng video lên [Tripc.vn](https://tripc.vn/tripc-select/create)**.

---

## 1. Luồng hoạt động tổng quan

```text
  [1] Điền link TikTok + tên quán vào links.txt -> python tai-video.py
         │  -> Tải video không logo (.mp4) vào MP4/ với tên = <Tên quán>.mp4
         │  -> Ghi lịch sử vào links-da-tai.txt & tự xóa dòng đã xử lí khỏi links.txt
         ▼
  [2] python gemini.py
         │  -> Tra cứu địa chỉ thật trên Google Maps (Playwright chạy ẩn)
         │  -> Gửi tên quán + địa chỉ cho Gemini viết mô tả tiếng Anh, giá từ, hashtag
         │  -> Ghi vào danh-sach-video.md & thêm vào hang-doi-dang.md
         ▼
  [3] python tripc_tool_ui.py
         │  -> Giao diện chọn Danh mục, Loại chi tiết, kiểm tra/sửa thông tin
         │  -> Lưu ra lua-chon.json
         ▼
  [4] python uploader.py
            -> Mở trình duyệt bằng profile riêng (~/.tripc-chrome-profile)
            -> Tự động thực hiện Bước 1 -> 4 và đăng video theo hàng đợi
```

---

## 2. Cấu trúc thư mục

| File / Thư mục | Chức năng |
| --- | --- |
| `MP4/` | Thư mục chứa các file `.mp4` cần đăng. **Tên file phải là tên quán/địa điểm** để `gemini.py` tra cứu chính xác. |
| `tai-video.py` | Tải video TikTok không logo từ `links.txt` bằng `yt-dlp` vào `MP4/` và đổi tên thành `<Tên quán>.mp4`. |
| `links.txt` | Danh sách đầu vào cho `tai-video.py`, mỗi dòng dạng `<link TikTok> \| <Tên quán>` (UTF-8). |
| `links-da-tai.txt` | Nhật ký các video đã tải xong (kèm thời lượng, dung lượng MB) hoặc đã bỏ qua (`đã có sẵn`, `bài ảnh`, `trùng link`). |
| `loi-tai-video.log` | Nhật ký các link tải bị lỗi (các dòng lỗi được giữ nguyên trong `links.txt` để chạy lại). |
| `gemini.py` | Tra cứu địa chỉ thật trên Google Maps (qua Playwright chạy ẩn), rồi gọi Gemini API viết mô tả tiếng Anh, giá thấp nhất và 4–5 hashtag. |
| `gemini_key.txt` | File chứa Gemini API Key (1 dòng duy nhất, tự tạo trên từng máy; đã được `.gitignore` loại trừ). |
| `tripc_tool_ui.py` | Giao diện Tkinter tái hiện Bước 3/4 của TripC để bạn chọn danh mục, loại chi tiết, chỉnh sửa và lưu vào `lua-chon.json`. |
| `uploader.py` | Script Playwright tự động mở Chrome/Chromium và đăng từng video trong hàng đợi lên `tripc.vn/tripc-select/create`. |
| `danh-sach-video.md` | Lưu địa điểm, mô tả, hashtag, giá từ của từng video (do `gemini.py` ghi hoặc bạn sửa tay). |
| `hang-doi-dang.md` | Danh sách video chờ đăng theo thứ tự. Đăng xong video nào, `uploader.py` tự xóa video đó khỏi hàng đợi. |
| `lua-chon.json` | Lưu lựa chọn danh mục, loại chi tiết, giá, đường dẫn đặt chỗ, giảm giá... của từng video. |
| `danh-muc.json` | Dữ liệu danh mục & loại chi tiết để `tripc_tool_ui.py` hiển thị. |

---

## 3. Yêu cầu hệ thống & Cài đặt

### Yêu cầu
- **Python 3.10+** (có sẵn `tkinter` nếu cài từ python.org trên Windows/macOS; trên Ubuntu/Debian nếu thiếu chạy `sudo apt install python3-tk`).
- **Google Chrome** cài trên máy *(hoặc dùng Chromium của Playwright nếu máy chưa cài Chrome)*.
- **Gemini API Key** (lấy miễn phí tại [Google AI Studio](https://aistudio.google.com/)).

### Các bước cài đặt trên máy mới

1. **Tải mã nguồn về máy**
   ```bash
   git clone https://github.com/trungkienn21/TripC.git
   cd TripC
   ```

2. **Tạo và kích hoạt môi trường ảo (khuyên dùng)**

   - **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```
     *(Nếu PowerShell báo lỗi chặn script `Activate.ps1`, chạy `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` rồi kích hoạt lại, hoặc gọi trực tiếp `.\.venv\Scripts\python.exe`.)*

   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Cài thư viện `playwright` và `yt-dlp`**
   ```bash
   pip install playwright yt-dlp
   ```
   *(Chỉ cần chạy thêm lệnh dưới đây **nếu máy chưa cài Google Chrome** để dùng Chromium đi kèm của Playwright:)*
   ```bash
   playwright install chromium
   ```

4. **Tạo file API key cho Gemini**
   Tạo file `gemini_key.txt` ngay trong thư mục gốc `TripC/`, dán **1 dòng duy nhất** là API key của bạn rồi lưu lại (không thêm dấu ngoặc kép hay khoảng trắng thừa).

---

## 4. Hướng dẫn sử dụng chi tiết

### Bước 1: Tải video TikTok về `MP4/` (`tai-video.py`) hoặc copy video thủ công

**Cách A — Tải tự động từ link TikTok:**
1. Tạo file `links.txt` (UTF-8) trong thư mục gốc `TripC/` (nếu chưa có, chạy `python tai-video.py` lần đầu để tool tự tạo file mẫu).
2. Điền mỗi dòng 1 video theo định dạng `<link TikTok> | <Tên quán>` (hỗ trợ cả link rút gọn `vm.tiktok.com/...`, giữ nguyên dấu tiếng Việt; dòng trống và dòng bắt đầu bằng `#` được bỏ qua):
   ```text
   https://www.tiktok.com/@pho.126.dalat/video/7673783279438269717 | Phở 126
   https://www.tiktok.com/@anchoicungzizi/video/7523872051724291346 | Phở Hiếu
   ```
3. Chạy thử xem trước rồi tải thật:
   ```bash
   # Xem trước sẽ tải những video nào (không tải thật, không sửa file)
   python tai-video.py --dry-run

   # Tải toàn bộ danh sách trong links.txt
   python tai-video.py

   # Chỉ tải 1 quán cụ thể (khớp tên, không phân biệt hoa/thường)
   python tai-video.py --one "Phở 126"

   # Dùng file link khác hoặc thư mục gốc khác
   python tai-video.py --file ds.txt --dir K:\TripC
   ```
   - Video tải xong (không logo, `.mp4`) được đổi tên thành `MP4\<Tên quán>.mp4`, xóa dòng khỏi `links.txt` (ghi nguyên tử) và ghi thời lượng (giây) + dung lượng (MB) vào `links-da-tai.txt`.
   - Tự bỏ qua bài ảnh (`/photo/`), file đã có sẵn và link trùng nhau; nghỉ `2.5s` giữa các lần tải và tự dừng nếu lỗi 3 lần liên tiếp.

**Cách B — Copy thủ công:** Copy trực tiếp các file `.mp4` vào thư mục `MP4/`, đặt tên file theo tên quán/địa điểm (vd `Banh uot long ga Trang Da Lat.mp4`, `Banh can Le Da Lat.mp4`).

*(Nếu để video ở thư mục khác khi chạy `gemini.py`/`uploader.py`, có thể đặt biến môi trường `TRIPC_MP4_DIR`.)*

---

### Bước 2: Tra cứu địa chỉ Google Maps & viết mô tả bằng Gemini (`gemini.py`)

Chạy:
```bash
python gemini.py
```
Hoặc tra cứu lại bắt buộc cho một video cụ thể:
```bash
python gemini.py "Banh can Le Da Lat.mp4"
```

**Cơ chế hoạt động:**
- Tự mở Google Maps chạy ẩn (qua Playwright) để lấy **tên quán + địa chỉ thật**; nếu Google Maps không tìm ra (hoặc máy chưa cài Playwright), tự dự phòng bằng Gemini.
- Gửi tên quán + địa chỉ vừa lấy được cho Gemini viết mô tả tiếng Anh, khoảng giá và 4–5 hashtag.
- Chỉ tra cứu những video chưa có đủ thông tin (địa chỉ có số nhà + mô tả) trong `danh-sach-video.md`.
- Tự động thêm tên video vào `hang-doi-dang.md` nếu chưa có.
- Thứ tự model trong `MODELS`: `gemini-3.5-flash-lite` -> `gemini-flash-latest` -> `gemini-3.8-flash`. Nếu model đang dùng bị quá tải (`503`/`429`), script tự chờ ngắn (`[2, 5]` giây) rồi chuyển sang model kế tiếp.

---

### Bước 3: Chọn danh mục & hoàn thiện chi tiết (`tripc_tool_ui.py`)

Mở giao diện:
```bash
python tripc_tool_ui.py
```

Trong giao diện:
1. Chọn video cần chỉnh ở danh sách phía trên.
2. Kiểm tra/chỉnh sửa **Địa điểm**, **Mô tả ngắn**, **Giá từ**, **Đường dẫn đặt chỗ / mua**, **Giảm giá**, **Hashtag**.
3. Chọn **Danh mục** (ví dụ: `Ăn`, `Uống`, `Khách sạn`, `Nhà ở`...) và các **Loại chi tiết** phù hợp.
4. Nếu hàng đợi có nhiều video cùng loại (vd đều là quán phở/quán ăn), có thể bấm **"Áp dụng cho tất cả video"** để áp nhanh danh mục & loại chi tiết cho toàn bộ hàng đợi.
5. Bấm lưu/tiếp tục để ghi ra `lua-chon.json`.

> **Lưu ý:** `uploader.py` sẽ **bỏ qua** những video chưa có trường `danh_muc` trong `lua-chon.json` để tránh đăng sai.

---

### Bước 4: Đăng nhập TripC lần đầu (chỉ 1 lần trên mỗi máy)

Tool sử dụng một **profile trình duyệt riêng** tại:
- Windows: `C:\Users\<TenUser>\.tripc-chrome-profile`
- macOS / Linux: `~/.tripc-chrome-profile`

Vì tách khỏi thư mục `User Data` mặc định của Chrome:
- Không bị lỗi chặn remote debugging trên **Chrome 136+**.
- Không xung đột và không cần tắt Chrome cá nhân bạn đang mở.
- Không cần truyền `--profile` hay `--close-chrome` khi đổi sang máy khác.

**Cách đăng nhập lần đầu (khuyên dùng nếu đăng nhập bằng Google):**
```bash
python uploader.py --login
```
1. Cửa sổ Chrome thuần (không gắn automation) sẽ mở trang `https://tripc.vn/tripc-select/create`.
2. Bấm đăng nhập tài khoản TripC (chỉ đăng nhập trên trang TripC, **không cần bật đồng bộ tài khoản Chrome**).
3. Đăng nhập xong, **đóng hẳn cửa sổ Chrome đó lại**. Từ các lần chạy sau, tool tự nhớ phiên đăng nhập và chạy thẳng.

---

### Bước 5: Chạy tự động đăng video (`uploader.py`)

Nên chạy thử chế độ `--dry-run` (chạy đủ bước chọn video, gắn vị trí, điền chi tiết, **dừng trước nút Đăng**) trước khi đăng thật:

```bash
# Test nhanh 1 video đầu tiên (không đăng thật)
python uploader.py --dry-run --one

# Test toàn bộ hàng đợi (không đăng thật)
python uploader.py --dry-run

# Đăng thật 1 video đầu tiên
python uploader.py --one

# Đăng thật toàn bộ video trong hang-doi-dang.md (nghỉ 7s giữa 2 video)
python uploader.py

# Chỉ đăng 1 video cụ thể trong hàng đợi
python uploader.py --video "Banh uot long ga Trang Da Lat.mp4"
```

**Tính năng tự động của `uploader.py`:**
- Tự động bấm tắt popup `Notice` (`I UNDERSTAND` / `Tôi đã hiểu`) mỗi khi trang hiện thông báo.
- Nếu chưa đăng nhập, tự dừng chờ tối đa 5 phút để bạn đăng nhập tay ngay trên cửa sổ đang mở rồi chạy tiếp.
- Hỗ trợ tự khớp tên danh mục mới/cũ trên giao diện TripC (vd `Ăn` -> `Ăn uống`, `Uống` -> `Đồ uống`, `Co-work` -> `Không gian làm việc chung`...).
- Nếu gặp lỗi ở một video, tự chụp ảnh màn hình lưu thành `loi-<ten-video>.png` để kiểm tra và tự dừng nếu lỗi 3 video liên tiếp.
- Đăng thành công video nào sẽ tự xóa video đó khỏi `hang-doi-dang.md`.

---

## 5. Biến môi trường tùy chọn

| Biến môi trường | Tác dụng |
| --- | --- |
| `TRIPC_DIR` | Thư mục gốc cho `tai-video.py` (mặc định là thư mục chứa script / `K:\TripC`). |
| `TRIPC_MP4_DIR` | Đường dẫn thư mục chứa video `.mp4` cho `gemini.py` và `uploader.py` (mặc định `./MP4`). |
| `TRIPC_CHROME_PROFILE` | Đường dẫn thư mục profile trình duyệt riêng (mặc định `~/.tripc-chrome-profile`). |
| `TRIPC_CHROME_EXE` | Đường dẫn trực tiếp tới file chạy Google Chrome nếu cài ở vị trí đặc biệt. |

---

## 6. Xử lý lỗi thường gặp

- **Lỗi tải TikTok (`Unsupported URL`, không lấy được dữ liệu)**
  - **Nguyên nhân:** TikTok mới đổi cấu trúc trang hoặc phiên bản `yt-dlp` đã cũ.
  - **Cách xử lý:** Cập nhật `yt-dlp` lên bản mới nhất rồi chạy lại (các dòng lỗi vẫn còn nguyên trong `links.txt`):
    ```bash
    pip install -U yt-dlp
    ```

- **Lỗi `Failed to create a ProcessSingleton for your profile directory`**
  - **Nguyên nhân:** Cửa sổ Chrome của tool (`~/.tripc-chrome-profile`) từ lần chạy trước (hoặc từ `--login`) vẫn đang mở.
  - **Cách xử lý:** Đóng hết cửa sổ Chrome của tool rồi chạy lại lệnh.

- **Google báo *"Trình duyệt hoặc ứng dụng này có thể không an toàn"***
  - **Nguyên nhân:** Google OAuth chặn khi đăng nhập trực tiếp từ phiên Playwright.
  - **Cách xử lý:** Đóng cửa sổ đó, chạy `python uploader.py --login` để đăng nhập bằng Chrome thuần 1 lần, đóng cửa sổ rồi chạy lại `python uploader.py --dry-run`.

- **Lỗi không tìm thấy danh mục / nút ở Bước 3 (vd `Không tìm thấy danh mục 'Ăn'`)**
  - **Nguyên nhân:** Giao diện web TripC đang để Tiếng Anh hoặc bị Google Dịch của Chrome dịch lệch chữ.
  - **Cách xử lý:** Chuyển ngôn ngữ trên chính trang TripC sang **Tiếng Việt** và **tắt Google Dịch tự động** cho `tripc.vn`.

- **Video bị bỏ qua khi chạy `uploader.py`**
  - Kiểm tra lại: file `.mp4` có nằm trong `MP4/`, tên có trong `hang-doi-dang.md`, và video đó đã được chọn `danh_muc` trong `lua-chon.json` (qua `tripc_tool_ui.py`) chưa.

- **Lỗi `schannel: SEC_E_UNTRUSTED_ROOT` khi `git push` trên Windows**
  - Chạy push với OpenSSL backend của Git:
    ```powershell
    git -c http.sslBackend=openssl push origin main
    ```
