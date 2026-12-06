# Tài liệu Thiết kế: Tính năng Luyện Shadowing Tiếng Anh Local (`voice-evaluator`)

**Ngày tạo:** 2026-12-06  
**Trạng thái:** Chờ người dùng duyệt  
**Quy mô dự án:** Project (Mở rộng tích hợp trực tiếp vào `voice-evaluator/`)

---

## 1. Mục đích & Bối cảnh (Intent & Why)

Mở rộng ứng dụng `voice-evaluator` hiện có thêm tính năng **Shadowing** (nói nhại theo giọng mẫu) để phục vụ lộ trình luyện phản xạ nói, ngữ điệu và phát âm tiếng Anh của người dùng (tham chiếu từ `sessions/teaching/2026-11-15-hoc-tieng-anh.md` — mục 6: *"Kỹ thuật Shadowing & Tự độc thoại (Self-talk)"*).

Khác với chế độ **Đánh giá nói tự do** (tập trung chấm ngữ pháp và từ vựng người học tự đặt câu), chế độ **Shadowing** cung cấp **bài mẫu chuẩn** từ nhiều nguồn (link YouTube, đoạn văn bản tiếng Anh, hoặc file audio có sẵn). Người dùng nghe bài mẫu, điều khiển phát lặp/tốc độ theo từng câu hoặc cả đoạn, thu âm nói nhại lại, và nhận đánh giá đối chiếu trực tiếp từng từ kèm âm thanh so sánh giữa giọng mẫu và giọng của mình — hoàn toàn chạy **100% AI local** trên máy cá nhân.

---

## 2. Mục tiêu, Ngoài phạm vi & Phản mục tiêu (Goals, Non-Goals, Anti-Goals)

### Goals (Mục tiêu cần đạt)
1. **Tích hợp liền mạch:** Bổ sung mục **Shadowing** (`/shadowing`, `/shadowing/:id`) ngay trên thanh điều hướng Header của `voice-evaluator` hiện tại.
2. **Hỗ trợ 3 nguồn bài mẫu đầu vào:**
   - **Link YouTube:** Nhập URL + mốc cắt `start_sec` / `end_sec` (tùy chọn; giới hạn tối đa **180 giây / 3 phút** mỗi bài tập) → `yt-dlp` + `ffmpeg` trích audio sạch → `mlx-whisper` tự tách thành danh sách **từng câu có timestamp từng từ**.
   - **Đoạn văn tiếng Anh:** Dán văn bản (tối đa **600 từ**) + chọn giọng đọc (`en_US` nữ/nam, `en_GB` nữ/nam) → tách câu tự động và sinh audio mẫu 100% local bằng **Kokoro Neural TTS (`kokoro-onnx`, ~300 MB)** kèm timestamp từng câu chính xác (tự động fallback về macOS `say` nếu chưa có file model Kokoro).
   - **File audio mẫu có sẵn:** Tải lên `.mp3`, `.wav`, `.m4a`, `.webm`, `.ogg` (tối đa `50 MB` / `5 phút`) → `mlx-whisper` tự tách câu & timestamp.
3. **Chế độ luyện Kết hợp (Từng câu + Cả đoạn):**
   - Trình phát bài mẫu hỗ trợ đổi tốc độ (`0.75x`, `0.85x`, `1.0x`, `1.15x`, `1.25x`), bật/tắt **Lặp câu (Loop)**, chuyển câu trước/sau, và chế độ **Làm mờ chữ (Blind mode)** để luyện tai nghe.
   - Cho phép thu âm nhại trực tiếp cho **1 câu đang chọn** hoặc **toàn bộ bài mẫu** (hỗ trợ nghe xong rồi nhại hoặc vừa nghe mẫu vừa thu).
4. **Chấm điểm Shadowing khách quan & thực chiến (thang 0–100):**
   - **Word-level diff alignment (xác định):** So khớp từng từ giữa bản nhại (nhận diện qua `mlx-whisper`) và **văn bản mẫu gốc**, tô màu trực quan: **Đúng (xanh)**, **Đọc sai/nhầm từ (đỏ)**, **Bỏ sót (gạch ngang)**, **Thêm thừa (vàng)**, và **Phát âm yếu (viền cam khi Whisper confidence `< 0.65`)**.
   - **So sánh nhịp điệu & tốc độ:** Đối chiếu `user_wpm` vs `ref_wpm`, `user_duration` vs `ref_duration`, số khoảng ngắt dài `> 1.0s`.
   - **Thang điểm 0–100 (3 trụ cột + điểm tổng):**
     - `accuracy` (Độ chính xác văn bản, 0–100): tính **xác định** từ word-level alignment (`round(max(0.0, 1.0 - wer) * 100)`).
     - `pronunciation` (Phát âm, 0–100): Ollama chấm dựa trên `low_confidence_words` của Whisper và các từ đọc sai/thay thế.
     - `rhythm_fluency` (Nhịp điệu & Trôi chảy, 0–100): Ollama chấm dựa trên độ lệch tốc độ so với bản gốc (`user_wpm` vs `ref_wpm`), `speech_ratio` và `long_pauses`.
     - `overall = round(0.40 * accuracy + 0.35 * pronunciation + 0.25 * rhythm_fluency)` (backend tự tính).
   - **Phản hồi thực chiến (`VI`/`EN`):** Danh sách từ cần luyện lại kèm phiên âm IPA & mẹo đọc, nhận xét nhịp điệu, và cụm nút **Nghe giọng mẫu vs Nghe giọng mình** đặt cạnh nhau để tự đối chiếu ngay lập tức.
5. **Thư viện bài mẫu & Theo dõi luyện tập:** Lưu bài mẫu và lịch sử mọi lần nhại vào SQLite cục bộ để luyện lại một bài nhiều lần và thấy điểm số cải thiện.

### Non-Goals (Ngoài phạm vi)
- Không tải hoặc nhúng phát file video YouTube (chỉ trích audio + phụ đề đồng bộ từng câu để gọn nhẹ và hoạt động offline sau khi tạo bài — ghi chú rõ là Our Call).
- Không tách nhạc nền (vocal separation) cho video có nhạc nền quá lớn.
- Không phân tích đường cong cao độ (F0 pitch contour) ở mức DSP chuyên sâu.
- Không đồng bộ cloud hay chia sẻ thư viện bài mẫu giữa nhiều người dùng.

### Anti-Goals (Thất bại dù chạy được về mặt kỹ thuật)
- Tải toàn bộ video YouTube dài 45–60 phút làm treo app hoặc tốn hàng GB ổ đĩa khi người dùng quên nhập mốc cắt.
- Để LLM tự chấm cảm tính điểm `accuracy` khiến đọc đúng hết vẫn bị chấm sai hoặc bỏ sót từ bị nuốt.
- Làm gãy app nếu chưa tải file model Kokoro (~300 MB) — phải fallback mượt sang macOS `say` kèm trạng thái rõ trong `/api/health`.
- Làm ảnh hưởng hoặc hỏng luồng **Đánh giá nói tự do** và **Lịch sử** hiện có (toàn bộ 25 backend tests & 4 frontend tests hiện tại phải tiếp tục pass 100%).

---

## 3. Ràng buộc & Tích hợp với Hệ thống Hiện tại (Constraints)

- **Cấu trúc tích hợp:** Mở rộng trực tiếp trong `voice-evaluator/` (dùng chung FastAPI app, SQLite `voice-evaluator/data/app.db`, và Vite/React frontend; không sửa `sessions/`).
- **Hàng đợi xử lý tuần tự dùng chung (`asyncio.Queue`):** Mọi job nặng (`evaluation`, `shadowing_material`, `shadowing_attempt`) đi qua **cùng một hàng đợi tuần tự** trong `EvaluationWorker` để tại một thời điểm chỉ chạy tối đa 1 tác vụ AI (`mlx-whisper`, `Kokoro TTS`, hoặc `Ollama`) trên máy Mac 32 GB RAM.
- **Khôi phục job kẹt khi khởi động lại:** `mark_stale_jobs_failed()` trong startup lifespan phải xử lý thêm cả `shadowing_materials` và `shadowing_attempts` đang kẹt ở trạng thái trung gian (`queued`, `downloading`, `synthesizing`, `converting`, `transcribing`, `evaluating`).
- **Giới hạn an toàn cho các nguồn đầu vào:**
  - **YouTube:** Tối đa **180 giây (3 phút)** mỗi bài tập. Nếu không nhập `end_sec` (hoặc `end_sec - start_sec > 180`), backend tự động cắt đoạn `start_sec .. start_sec + 180` và đánh dấu `was_trimmed = true` để UI báo cho người dùng biết. Chấp nhận link `youtube.com/watch?v=...`, `youtu.be/...`, `youtube.com/shorts/...`.
  - **Đoạn văn:** Tối đa **600 từ** và **4,000 ký tự**.
  - **File audio mẫu upload:** `.mp3`, `.wav`, `.m4a`, `.webm`, `.ogg`, tối đa `50 MB` và `<= 300 giây` (5 phút).
  - **Bản thu nhại của người dùng:** Thời lượng hợp lệ `0.8 <= duration_sec <= 360.0` giây (cho phép nhại câu ngắn 2–3 từ, thấp hơn ngưỡng `2.0s` của chế độ nói tự do).
- **Lưu trữ & `.gitignore`:**
  - Audio bài mẫu lưu tại `voice-evaluator/data/shadowing/materials/`.
  - Audio giọng nhại lưu tại `voice-evaluator/data/shadowing/attempts/`.
  - Model Kokoro lưu tại `voice-evaluator/data/models/kokoro/` (`kokoro-v1.0.onnx` + `voices-v1.0.bin`, ~300 MB). Toàn bộ đã nằm trong `voice-evaluator/data/` nên tự động được `.gitignore`.
- **Thư viện/Công cụ bổ sung:**
  - `yt-dlp` (chạy qua Homebrew hoặc Python package trong `.venv`), `kokoro-onnx`, `soundfile` (bổ sung vào `requirements.txt` và `setup.sh`, kèm bước tải model Kokoro với fallback `say` nếu offline).

---

## 4. Các hướng tiếp cận đã cân nhắc (Approaches)

### Hướng 1 (Đã chọn): Toàn diện 100% Local — `yt-dlp` + Neural TTS `Kokoro` + `mlx-whisper` & `Ollama`
- **Cách hoạt động:** Dùng `yt-dlp` cắt audio đoạn YouTube chọn trước, `Kokoro` (fallback macOS `say`) đọc đoạn văn với ngữ điệu tự nhiên, `mlx-whisper` tách câu & timestamp cho cả bài mẫu lẫn bản nhại, bộ so khớp xác định tính `word_diff` + `accuracy`, và `Ollama` chấm `pronunciation` + `rhythm_fluency` + mẹo sửa.
- **Đánh đổi:** Giọng đọc mẫu cho đoạn văn tự nhiên gần người thật để tập shadowing đúng ngữ điệu; 100% local và dùng lại toàn bộ hạ tầng đã có. Đổi lại cần cài `yt-dlp` và tải model `kokoro` (~300 MB).

### Hướng 2 (Loại): Tối giản không thêm model — `yt-dlp` + chỉ dùng macOS `say`
- **Lý do loại:** Giọng `say` mặc định nghe đều và máy móc, thiếu nhấn trọng âm và ngữ điệu tự nhiên vốn là trọng tâm của phương pháp Shadowing.

### Hướng 3 (Loại): Nhúng YouTube Iframe + Dán transcript thủ công
- **Lý do loại:** Không tự động tách câu & lặp chính xác từng câu A–B, phải tự kiếm transcript dán tay, không đo được tốc độ WPM giọng mẫu, và không luyện offline được.

---

## 5. Thiết kế chi tiết (Detailed Design)

### 5.1. Ranh giới quyết định: Người dùng đã chọn vs. Đề xuất mặc định (Our Calls)

**Phần người dùng đã quyết định:**
- Giao diện Shadowing hiển thị bài mẫu (từ YouTube, đoạn văn, hoặc file audio), người dùng thu âm nhại theo và app chấm điểm.
- Chế độ luyện **Kết hợp**: vừa nghe/lặp/thu riêng **từng câu**, vừa hỗ trợ **cả đoạn**.
- Kiến trúc theo **Hướng 1** (`yt-dlp` + `Kokoro` Neural TTS local + `mlx-whisper` & `Ollama`).

**Phần đề xuất mặc định của thiết kế (Our Calls — người dùng có thể yêu cầu điều chỉnh):**
1. **YouTube trích Audio + Phụ đề đồng bộ từng câu:** Không tải file video nặng; hiển thị liên kết mở video gốc trên YouTube khi người dùng muốn tự xem khẩu hình.
2. **Ngưỡng độ dài cho bản nhại câu ngắn:** Hạ ngưỡng tối thiểu từ `2.0s` (nói tự do) xuống **`0.8s`** cho bài nhại Shadowing để không chặn các câu ngắn 2–3 từ.
3. **Công thức điểm Shadowing:**
   - `accuracy = round(max(0.0, 1.0 - wer) * 100)` tính xác định từ `word_diff`, với `wer = (substitutions + deletions + insertions) / max(1, ref_word_count)`.
   - `overall = round(0.40 * accuracy + 0.35 * pronunciation + 0.25 * rhythm_fluency)`.
4. **Chỉnh sửa nhanh câu mẫu (Inline sentence edit):** Cho phép người dùng sửa lại text của một câu mẫu (giữ nguyên mốc `start`/`end`) trong trường hợp `mlx-whisper` nghe nhầm tên riêng hoặc thuật ngữ từ video YouTube, đảm bảo việc so khớp chữ ở các lần nhại luôn chính xác.
5. **Giọng Kokoro & Cơ chế tách câu:**
   - 4 giọng mặc định: `af_heart` (US Female — mặc định), `am_michael` (US Male), `bf_emma` (UK Female), `bm_george` (UK Male); fallback macOS `say` (`Samantha` cho US, `Daniel` cho UK) nếu thiếu model Kokoro.
   - Với **đoạn văn**: tách câu theo dấu `.`, `?`, `!` trước khi gọi TTS từng câu rồi ghép lại thành 1 file audio hoàn chỉnh — nhờ đó biết **chính xác tuyệt đối** mốc `start`/`end` của từng câu mà không cần chạy lại Whisper cho bài văn bản!
   - Với **YouTube / File audio**: chạy `mlx-whisper` (`language="en"`, `word_timestamps=True`), gom `WordItem` thành từng câu dựa trên dấu kết thúc câu (`.`, `?`, `!`) hoặc ngắt câu tự nhiên khi có khoảng lặng `> 1.2s` và câu đã dài `>= 12 từ` (cũng tách nếu vượt `28 từ`).

---

### 5.2. Pipeline Xử lý & Hợp đồng Dữ liệu (Backend)

#### Luồng tạo Bài mẫu (`shadowing_materials`)
1. **YouTube (`POST /api/shadowing/materials/youtube`):**
   - Kiểm tra URL YouTube hợp lệ; chuẩn hóa `start_sec` (`>= 0`, mặc định `0`) và `end_sec`. Nếu không có `end_sec` hoặc `end_sec - start_sec > 180`, chốt khoảng tải là `[start_sec, start_sec + 180]`.
   - Worker (`downloading` → `transcribing` → `ready`): dùng `yt-dlp` tải audio đoạn cắt (dùng `--download-sections "*START-END"` hoặc tải audio rồi `ffmpeg` cắt đúng `[start_sec, end_sec]`, chuyển về `16kHz mono PCM WAV` / `.m4a` phát lại), kiểm tra `duration_sec >= 2.0`, chạy `mlx-whisper`, tách `sentences` + tính `ref_wpm`.
2. **Đoạn văn (`POST /api/shadowing/materials/text`):**
   - Kiểm tra `text` không rỗng và `<= 600 từ` / `4,000 ký tự`.
   - Worker (`synthesizing` → `ready`): tách đoạn văn thành các câu; sinh audio từng câu bằng **Kokoro** (hoặc fallback `say` → WAV), chèn khoảng nghỉ `0.35s` giữa các câu rồi ghép thành 1 file audio duy nhất (`wav`/`m4a`), ghi nhận `start`/`end` chính xác từng câu và tính `ref_wpm` từ tổng số từ trên tổng thời lượng nói.
3. **Audio Upload (`POST /api/shadowing/materials/audio`):**
   - Kiểm tra đuôi file & `<= 50 MB`.
   - Worker (`converting` → `transcribing` → `ready`): chuẩn hóa bằng `ffmpeg` (`duration <= 300s`), chạy `mlx-whisper`, tách `sentences` + tính `ref_wpm`.

#### Luồng chấm Lần nhại (`shadowing_attempts`)
1. **Nhận bản thu (`POST /api/shadowing/materials/{id}/attempts`):**
   - Nhận file audio thu âm, `sentence_index` (`null` nếu luyện cả bài, số nguyên nếu luyện 1 câu), `feedback_language` (`vi` | `en`), `llm_model`.
   - Lưu file gốc và xếp vào hàng đợi tuần tự.
2. **Bước 1 (`converting`):** `ffmpeg` chuyển sang `16kHz mono WAV`, kiểm tra `0.8 <= duration_sec <= 360.0`.
3. **Bước 2 (`transcribing`):** `mlx-whisper` nhận diện lời nhại thành `spoken_text` + `words`. Nếu rỗng → `failed`. Tính chỉ số âm học (`user_wpm`, `long_pauses`, `speech_ratio`, `low_confidence_words`).
4. **Bước 3 (Word-level alignment — xác định):**
   - Chuẩn hóa chữ thường, bỏ dấu câu ngoài rìa, tách các dạng viết tắt phổ biến đồng nhất giữa 2 phía.
   - Dùng `difflib.SequenceMatcher` đối chiếu mảng từ của `reference_text` và `spoken_text` để tạo mảng `word_diff`:
     `[{ ref_word, spoken_word, status: "correct"|"substituted"|"missed"|"extra", start, end, confidence }]`.
   - Tính `accuracy` (`0–100`) xác định từ số lượng `correct / substituted / missed / extra`.
5. **Bước 4 (`evaluating` — Ollama):**
   - Gửi `reference_text`, `spoken_text`, `word_diff` (tóm tắt từ sai/thiếu/thừa), `low_confidence_words`, `user_wpm` vs `ref_wpm`, `user_duration` vs `ref_duration`, `long_pauses`, và `feedback_language` tới Ollama (`num_ctx: 8192`, `temperature: 0.2`, JSON Schema `format`, retry tối đa 1 lần).
   - JSON trả về gồm:
     - `pronunciation_score` (`0–100`), `rhythm_fluency_score` (`0–100`).
     - `summary`: `{ overall_comment, strengths[], improvements[] }`.
     - `pronunciation_tips`: `[{ word, ipa, issue_type: "mispronounced"|"low_confidence"|"missed", tip }]` (lọc bám sát `low_confidence_words` và các từ `substituted`/`missed` thực tế).
     - `rhythm_feedback`: `{ pace_comparison: "too_slow"|"good"|"too_fast", comment, tips[] }`.
   - Backend tự tính `score_overall` theo trọng số `40 / 35 / 25`.

#### Danh sách API Endpoints mới (`/api/shadowing/*` & `/api/health`)
- `GET /api/health` (bổ sung `yt_dlp_available: bool`, `tts_engine: "kokoro" | "macos_say" | "none"`).
- `POST /api/shadowing/materials/youtube` → `202` `ShadowingMaterialRecord`
- `POST /api/shadowing/materials/text` → `202` `ShadowingMaterialRecord`
- `POST /api/shadowing/materials/audio` → `202` `ShadowingMaterialRecord`
- `GET /api/shadowing/materials` → `list[ShadowingMaterialListItem]` (kèm `attempt_count`, `best_score`)
- `GET /api/shadowing/materials/{id}` → `ShadowingMaterialRecord`
- `PATCH /api/shadowing/materials/{id}/sentences/{sentence_index}` → cập nhật `text` câu mẫu
- `GET /api/shadowing/materials/{id}/audio` → HTTP Range `FileResponse`
- `DELETE /api/shadowing/materials/{id}` → `204` (xóa bài mẫu + toàn bộ attempts & file audio)
- `POST /api/shadowing/materials/{id}/attempts` → `202` `ShadowingAttemptRecord`
- `GET /api/shadowing/materials/{id}/attempts` → `list[ShadowingAttemptListItem]`
- `GET /api/shadowing/attempts/{attempt_id}` → `ShadowingAttemptRecord`
- `GET /api/shadowing/attempts/{attempt_id}/audio` → HTTP Range `FileResponse`
- `DELETE /api/shadowing/attempts/{attempt_id}` → `204`

---

### 5.3. Lược đồ SQLite (Mở rộng `voice-evaluator/data/app.db`)

- **Bảng `shadowing_materials`:**
  `id` (PK), `title`, `source_type` (`youtube` | `text` | `audio`), `source_url` (nullable), `voice_id` (nullable), `audio_path`, `duration_sec`, `ref_wpm`, `was_trimmed` (INTEGER 0/1), `status` (`queued` | `downloading` | `synthesizing` | `converting` | `transcribing` | `ready` | `failed`), `error_message`, `full_text`, `sentences_json`, `created_at`.
- **Bảng `shadowing_attempts`:**
  `id` (PK), `material_id` (FK → `shadowing_materials.id` ON DELETE CASCADE), `sentence_index` (INTEGER nullable), `reference_text`, `ref_duration_sec`, `ref_wpm`, `audio_path`, `duration_sec`, `status` (`queued` | `converting` | `transcribing` | `evaluating` | `completed` | `failed`), `error_message`, `feedback_language`, `llm_model`, `spoken_text`, `words_json`, `word_diff_json`, `metrics_json`, `feedback_json`, `score_overall`, `score_accuracy`, `score_pronunciation`, `score_rhythm_fluency`, `created_at`.

*(Bật `PRAGMA foreign_keys = ON` trên mỗi kết nối SQLite và xóa file audio vật lý khi xóa material.)*

---

### 5.4. Phác thảo Giao diện Người dùng (UI Sketch)

Thanh Header thêm tab **`Shadowing`** bên cạnh **`Đánh giá mới`** và **`Lịch sử`**.

#### Màn hình A: Thư viện & Tạo bài mẫu (`/shadowing`)
```text
+-----------------------------------------------------------------------+
| Voice Evaluator   [Đánh giá mới]  [Shadowing]  [Lịch sử]  ● Ready     |
+-----------------------------------------------------------------------+
|  Tạo bài mẫu Shadowing mới                                            |
|  [ Link YouTube ]   [ Đoạn văn tiếng Anh ]   [ Tải file Audio ]       |
|  +-----------------------------------------------------------------+  |
|  | URL YouTube: [ https://youtube.com/watch?v=...               ]  |  |
|  | Từ giây: [ 00:15 ]  Đến giây: [ 01:45 ]  (tối đa 3 phút/lượt)  |  |
|  | Tiêu đề (tùy chọn): [ Tech Lead Standup Tips                 ]  |  |
|  |                                         [ Tạo bài mẫu Shadowing ] |  |
|  +-----------------------------------------------------------------+  |
|                                                                       |
|  Thư viện bài mẫu của bạn                                             |
|  • Tech Lead Standup Tips   | YouTube | 01:30 | 8 câu | Best: 84/100  |
|  • Weekly Project Update    | Đoạn văn| 00:48 | 4 câu | Chưa luyện    |
+-----------------------------------------------------------------------+
```

#### Màn hình B: Phòng luyện Shadowing (`/shadowing/:id`)
```text
+-----------------------------------------------------------------------+
| <- Thư viện  "Tech Lead Standup Tips" (128 WPM)  [Mở video YouTube ↗] |
| Chế độ: (● Luyện từng câu) (○ Luyện cả bài)   [ ] Ẩn chữ (Blind)      |
+-----------------------------------------------------------------------+
|  TRÌNH PHÁT MẪU                                                       |
|  [▶ Câu #2]  00:12 / 00:19   Tốc độ: [0.75x][0.85x][1.0x*][1.15x]     |
|  [⟳ Lặp câu đang chọn: BẬT]   [← Câu trước]   [Câu sau →]            |
|                                                                       |
|  DANH SÁCH CÂU MẪU (Bấm để chọn & nghe)                               |
|  1. Yesterday we deployed the new caching layer.         [00:00-00:05] |
| >2. However, latency spiked right after the rollout. [✎] [00:06-00:11] |
|  3. Let's roll back and inspect the logs together.       [00:12-00:17] |
+-----------------------------------------------------------------------+
|  THU ÂM NHẠI & CHẤM ĐIỂM (Đang chọn: Câu #2)                         |
|  [ (●) Bắt đầu thu âm ]   Giải thích: (● VI) (○ EN)   [Chấm điểm]     |
|                                                                       |
|  KẾT QUẢ LẦN NHẠI GẦN NHẤT:  Tổng: 83 / 100                           |
|  Độ chính xác: 88 | Phát âm: 80 | Nhịp điệu: 81  (118 vs 128 WPM)     |
|  So sánh từng từ:                                                     |
|  [However] [latency] [spiked (0.52)] [right] [after] [~~the~~] [rollout] |
|  Nghe đối chiếu: [▶ Nghe giọng mẫu câu #2]  [▶ Nghe giọng của bạn]    |
|  Mẹo sửa:                                                             |
|  • "spiked" /spaɪkt/ — Nhớ bật âm cuối /kt/, tránh nuốt thành "spike" |
|  • Nhịp điệu hơi chậm hơn bản mẫu ~8%; nối mượt "right after".        |
+-----------------------------------------------------------------------+
```

---

## 6. Phần để lại cho người triển khai (What's Left to the Builder)

- **CSS & Giao diện chi tiết:** Kế thừa biến màu/bố cục trong `voice-evaluator/frontend/src/index.css` để màn hình Shadowing đồng nhất với phần còn lại của app.
- **Câu chữ chi tiết cho Prompt Ollama Shadowing:** Đảm bảo tuân thủ JSON schema và tập trung chấm phát âm + nhịp điệu (không chấm lại ngữ pháp của bài mẫu).
- **Thuật toán tách câu & chuẩn hóa từ khi so khớp:** Xử lý mượt dấu câu, số đếm và từ viết tắt (`don't`, `I'm`, `it's`) để không trừ điểm oan.
- **Bộ kiểm thử tự động:**
  - Unit tests cho `word_diff` + `accuracy`, bộ tách câu `segment_sentences`, TTS Kokoro + fallback `say`, và kiểm tra URL/giới hạn cắt YouTube.
  - Integration tests cho toàn bộ API `/api/shadowing/*`, kiểm tra `mark_stale_jobs_failed` với bảng mới, và chắc chắn toàn bộ 25 backend tests hiện có vẫn pass.
  - Component/page tests với Vitest cho `ShadowingLibraryPage` & `ShadowingPracticePage`, cộng thêm `npm run build` sạch sẽ.
