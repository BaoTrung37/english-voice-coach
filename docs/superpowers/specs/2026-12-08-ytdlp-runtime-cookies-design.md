# Tài liệu Thiết kế Ngắn: Hỗ trợ Node JS Runtime, Thông báo lỗi rõ ràng & Cookies tùy chọn cho `yt-dlp`

**Ngày tạo:** 2026-12-08  
**Trạng thái:** Chờ người dùng duyệt  
**Quy mô dự án:** Thay đổi nhỏ (Backend `voice-evaluator/backend/`)

---

## 1. Mục đích & Bối cảnh (Intent & Why)

Khi người dùng dán link YouTube trên trang Shadowing (`/shadowing`), `yt-dlp` hiện đang:
1. Cảnh báo thiếu JavaScript runtime vì mặc định chỉ bật `deno` (chưa cài), trong khi máy đã có sẵn `node v24.22.0`.
2. Trả thông báo lỗi stderr thô dài dòng bằng tiếng Anh khi YouTube áp dụng giới hạn `HTTP Error 429: Too Many Requests` hoặc cổng kiểm tra `Sign in to confirm you're not a bot`.

Mục tiêu là cấu hình tự động `--js-runtimes node`, trả thông báo lỗi tiếng Việt ngắn gọn kèm hướng dẫn thực tế, và hỗ trợ tùy chọn truyền file `cookies.txt` cá nhân qua biến môi trường.

---

## 2. Mục tiêu, Ngoài phạm vi & Phản mục tiêu (Goals, Non-Goals, Anti-Goals)

- **Goals:**
  - Tự động phát hiện `node` (`shutil.which("node")`) và truyền `--js-runtimes node:<path>` cho `yt-dlp` để khử cảnh báo thiếu JS runtime.
  - Chuẩn hóa lỗi khi YouTube trả `HTTP Error 429` / `Too Many Requests` hoặc `Sign in to confirm you're not a bot`: trả thông báo tiếng Việt súc tích, hướng dẫn 2 phương án dùng ngay (`Tải file Audio`, `Đoạn văn tiếng Anh`) và cách gắn file cookie cá nhân qua `VOICE_EVAL_YTDLP_COOKIES_FILE`.
  - Thêm cấu hình tùy chọn `ytdlp_cookies_file: Path | None = None` vào `Settings` (đọc từ `VOICE_EVAL_YTDLP_COOKIES_FILE`): nếu được đặt và file hợp lệ thì truyền `--cookies <path>`; nếu đặt mà file không tồn tại thì báo `YouTubeError` rõ ràng trước khi gọi `yt-dlp`.
- **Non-Goals:**
  - Không tự động trích xuất cookie từ trình duyệt (`--cookies-from-browser`).
  - Không tự động vượt CAPTCHA hoặc cơ chế chống bot.
  - Không bổ sung UI tải file cookie lên trình duyệt trong phạm vi thay đổi nhỏ này.
- **Anti-Goals:**
  - Nuốt mất chi tiết lỗi gốc với các lỗi `yt-dlp` khác (như video bị xóa, link hỏng, mất mạng).
  - Làm vỡ bất kỳ test nào trong 47 backend tests hiện có.

---

## 3. Ràng buộc (Constraints)

- Chỉ chỉnh sửa trong `voice-evaluator/backend/` (`config.py`, `youtube_service.py`, `worker.py`, và unit/API tests).
- Không chỉnh sửa `sessions/`, `voice-evaluator/frontend/`, hay thư mục khác ngoài phạm vi.

---

## 4. Các hướng tiếp cận đã cân nhắc (Approaches)

- **Hướng A (Đã chọn):** Tự động `--js-runtimes node` khi có `node` + biến môi trường tùy chọn `VOICE_EVAL_YTDLP_COOKIES_FILE` (`--cookies <path>`) + chuẩn hóa thông báo lỗi `429`/anti-bot. *Đánh đổi:* An toàn, minh bạch, không cần quyền truy cập Keychain trình duyệt.
- **Hướng B (Loại):** Dùng `--cookies-from-browser chrome/safari`. *Lý do loại:* Phụ thuộc quyền macOS Full Disk Access/Keychain khi chạy server nền, dễ lỗi phân quyền.
- **Hướng C (Loại):** Cài thêm `deno` qua Homebrew. *Lý do loại:* Dư thừa vì máy đã có `node v24.22.0` và `yt-dlp` hỗ trợ chính thức `--js-runtimes node`.

---

## 5. Quyết định Thiết kế & Phần để lại cho Builder

- **Quyết định thiết kế:**
  - Chỉ thêm `--js-runtimes node:<path>` khi `shutil.which("node")` tìm thấy; nếu thiếu `node` vẫn chạy `yt-dlp` bình thường.
  - Kiểm tra không phân biệt hoa thường trên `stderr` của `yt-dlp` cho `"sign in to confirm"` / `"not a bot"` và `"http error 429"` / `"too many requests"` để sinh thông báo tiếng Việt thân thiện; các lỗi khác giữ nguyên dạng `f"{tool_label} thất bại: {detail}"`.
- **Phần để lại cho người triển khai:** Câu chữ cụ thể của thông báo tiếng Việt và cấu trúc test cases trong `test_youtube_and_tts.py` & `test_shadowing_api.py`.
