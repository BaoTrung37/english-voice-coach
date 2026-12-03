# Tài liệu Thiết kế: Ứng dụng Đánh giá & Chấm điểm Giọng nói Tiếng Anh Local (Voice Evaluator)

**Ngày tạo:** 2026-12-03  
**Trạng thái:** Chờ người dùng duyệt  
**Quy mô dự án:** Project (Web App Local + Backend Python + Pipeline AI Local)

---

## 1. Mục đích & Bối cảnh (Intent & Why)

Ứng dụng cá nhân (giai đoạn đầu) giúp người dùng tự đánh giá trình độ nói tiếng Anh thông qua các file ghi âm có sẵn ("source voice") hoặc thu âm trực tiếp ngay trên trình duyệt.

- **Bối cảnh người dùng** (tham chiếu từ `sessions/teaching/2026-11-15-hoc-tieng-anh.md`): Hiện tại đạt TOEIC 710 (tương đương B1–B2 ở kỹ năng tiếp nhận), mục tiêu là phát triển giao tiếp tiếng Anh trong công việc và luyện tập tự độc thoại (self-talk) để cải thiện phản xạ nói.
- **Lý do chọn hướng thực chiến & 100% AI local:**
  - Luyện tập hàng ngày hoàn toàn miễn phí, không giới hạn lượt chấm hay phụ thuộc API key đám mây.
  - Bảo mật dữ liệu giọng nói tuyệt đối trên máy cá nhân.
  - Tập trung vào sửa lỗi cụ thể, thiết thực cho công việc và giao tiếp tự nhiên thay vì chỉ đưa ra điểm số chung chung hay ép theo khuôn mẫu thi cử cứng nhắc.

---

## 2. Mục tiêu, Ngoài phạm vi & Phản mục tiêu (Goals, Non-Goals, Anti-Goals)

### Goals (Mục tiêu cần đạt)
1. **100% AI Local:** Toàn bộ quy trình nhận diện giọng nói và chấm điểm chạy cục bộ trên Mac Apple Silicon (`arm64`, 32 GB RAM), không gửi audio hay văn bản ra bên ngoài.
2. **Đa nguồn đầu vào (nói tự do):** Hỗ trợ cả **tải file audio có sẵn** (`.mp3`, `.wav`, `.m4a`, `.webm`, `.ogg`) lẫn **thu âm trực tiếp** từ microphone trình duyệt; cho phép gắn tiêu đề/chủ đề tùy chọn cho mỗi bài nói.
3. **Chấm điểm thang 0–100:** Hiển thị điểm tổng quát và 4 điểm thành phần:
   - **Phát âm (Pronunciation)**
   - **Ngữ pháp (Grammar)**
   - **Từ vựng (Vocabulary)**
   - **Độ trôi chảy (Fluency)**
4. **Transcript tương tác đồng bộ Audio:** Hiển thị toàn bộ lời nói kèm khả năng bấm vào từng từ/đoạn để phát audio đúng thời điểm đó, đồng thời tô màu trực quan lỗi ngữ pháp và các từ phát âm chưa rõ.
5. **Phản hồi sửa lỗi thực chiến:**
   - Liệt kê câu sai ngữ pháp + câu sửa chuẩn + giải thích ngắn gọn.
   - Danh sách từ phát âm chưa rõ (dựa trên dữ liệu âm học thực tế) kèm phiên âm IPA và mẹo sửa miệng/âm tiết.
   - Gợi ý cách diễn đạt tự nhiên, chuyên nghiệp hơn phù hợp giao tiếp công việc.
   - Ghi chú điểm sáng từ vựng hoặc gợi ý nâng cấp từ vựng.
6. **Theo dõi tiến bộ:** Lưu lịch sử đánh giá vào SQLite cục bộ và vẽ biểu đồ xu hướng điểm theo thời gian.

### Non-Goals (Ngoài phạm vi giai đoạn 1)
- Không có hệ thống đăng nhập, phân quyền đa người dùng hay đồng bộ cloud.
- Không mô phỏng format thi IELTS/TOEIC cứng nhắc (không giới hạn thời gian thi, không ép đề bài bắt buộc).
- Không chạy căn chỉnh âm vị mức phoneme (như MFA hay `wav2vec2`).
- Không chấm điểm theo thời gian thực ngay lúc đang nói (xử lý sau khi kết thúc thu âm hoặc tải file xong).
- Không xây dựng ứng dụng mobile native (sử dụng qua trình duyệt web local).

### Anti-Goals (Thất bại dù chạy được về mặt kỹ thuật)
- **Nhận xét sáo rỗng, chung chung** (ví dụ: *"Phát âm khá tốt, cần cải thiện thêm ngữ pháp"*) mà không trích dẫn chính xác câu, từ và mốc thời gian người dùng đã nói.
- **Chấm gắt sai lệch do kỳ thị giọng không phải bản xứ** (accent bias): cần phân biệt rõ giữa từ bị nuốt âm/nói quá mờ không nhận diện được với ngữ âm tiếng Anh tự nhiên của người Việt.
- **Giao diện bị đơ hoặc không rõ trạng thái** trong lúc AI local đang xử lý audio dài.
- **Trải nghiệm thủ công rườm rà:** Sau khi khởi động app một lần, người dùng không phải gõ lệnh terminal cho mỗi lần chấm bài.

---

## 3. Ràng buộc & Môi trường thực tế (Constraints)

### Phần cứng & Công cụ hiện có (đã kiểm tra thực tế)
- **Máy:** macOS Apple Silicon (`arm64`), **32 GB RAM**.
- **Đã cài sẵn:** `node v24.22.0`, `npm`, `/opt/homebrew/bin/brew`, system `python3` (`3.9.6`).
- **Cần cài một lần khi setup:**
  - `python@3.12` qua Homebrew (vì `mlx-whisper` yêu cầu Python >= 3.10).
  - `ffmpeg` qua Homebrew (chuẩn hóa định dạng và đọc thời lượng audio).
  - `ollama` qua Homebrew hoặc app chính thức (chạy local LLM).

### Ràng buộc tổ chức dự án & lưu trữ
- Không chỉnh sửa hay làm xáo trộn thư mục `sessions/` hiện có trong repository.
- Toàn bộ mã nguồn ứng dụng đặt gọn trong thư mục `voice-evaluator/`.
- Dữ liệu người dùng sinh ra khi chạy (`voice-evaluator/data/audio/` và `voice-evaluator/data/app.db`) phải được thêm vào `.gitignore`.
- **Giới hạn file đầu vào:** Tối đa **50 MB** và tối đa **15 phút** mỗi lượt. Với file dài trên **5 phút**, giao diện hiển thị cảnh báo nhẹ về thời gian xử lý local có thể lâu hơn.

---

## 4. Các hướng tiếp cận đã cân nhắc (Approaches)

### Hướng 1 (Đã chọn): Pipeline 2 bước Local — `mlx-whisper` + `Ollama` + Web App Local
- **Cách hoạt động:** Dùng `mlx-whisper` (tối ưu cho Apple Silicon) để chuyển giọng nói thành văn bản kèm timestamp và độ tự tin từng từ, kết hợp tính toán các chỉ số trôi chảy xác định; sau đó đưa transcript + metadata âm học cho Local LLM qua `Ollama` phân tích ngữ pháp, từ vựng, diễn đạt và tổng hợp điểm số.
- **Đánh đổi:**
  - *Ưu điểm:* Cân bằng tốt nhất giữa tốc độ trên chip `arm64`, chất lượng sửa ngữ pháp/diễn đạt tự nhiên, tính ổn định JSON schema, và kiến trúc mô-đun dễ nâng cấp.
  - *Nhược điểm:* Cần cài đặt `ffmpeg` và `ollama` (tải ~10–11 GB model); đánh giá phát âm dựa trên độ rõ/confidence cấp độ từ của Whisper chứ chưa soi sâu tới từng âm vị (phoneme).

### Hướng 2 (Loại): Whisper + Model nhận diện âm vị (`wav2vec2`) + Local LLM
- **Lý do loại:** Cài đặt PyTorch và nhiều model phụ thuộc khá nặng, tốc độ chạy chậm hơn đáng kể, và dễ bị bắt lỗi quá gắt với giọng không phải bản xứ nếu không tinh chỉnh ngưỡng phức tạp.

### Hướng 3 (Loại): Một model Audio-LLM đa phương thức (`Qwen2-Audio`)
- **Lý do loại:** Tiêu tốn lượng lớn RAM/VRAM, khó kiểm soát định dạng JSON đầu ra ổn định, và không cung cấp timestamp chính xác từng từ để làm tính năng bấm vào chữ nhảy đúng đoạn audio.

---

## 5. Thiết kế chi tiết (Detailed Design)

### 5.1. Ranh giới quyết định: Người dùng đã chọn vs. Đề xuất mặc định (Our Calls)

**Phần người dùng đã quyết định:**
- Giai đoạn đầu phục vụ nhu cầu cá nhân, đánh giá trình độ nói tiếng Anh.
- Đầu vào hỗ trợ cả tải file ghi âm sẵn lẫn thu âm trực tiếp, tập trung nói tự do.
- Chấm theo thang 0–100 + sửa lỗi thực chiến (Phát âm, Ngữ pháp, Từ vựng, Độ trôi chảy, transcript chi tiết, gợi ý cách diễn đạt tự nhiên hơn).
- Sử dụng 100% AI local theo **Hướng 1 (Whisper + Ollama)**.

**Phần đề xuất mặc định của thiết kế (Our Calls — người dùng có thể yêu cầu điều chỉnh):**
1. **Cấu trúc mã nguồn & Công nghệ Web:**
   - Đặt trong `voice-evaluator/` gồm `backend/` (Python 3.12 venv + FastAPI + SQLite), `frontend/` (React + Vite + TypeScript), script `./setup.sh` (cài đặt dependencies một lần qua Homebrew/pip/npm và kiểm tra pull model Ollama) và script khởi động một lệnh `./start.sh` (khởi chạy backend & frontend, kiểm tra kết nối Ollama).
   - Khi backend khởi động lại, các job còn kẹt ở trạng thái `queued`/`converting`/`transcribing`/`evaluating` từ phiên trước (do tắt server đột ngột) sẽ tự động được chuyển sang `failed` với thông báo rõ ràng để người dùng bấm thử lại.
2. **Lựa chọn Model AI mặc định (tối ưu cho 32 GB RAM):**
   - **STT:** `mlx-whisper` với model `mlx-community/whisper-large-v3-turbo` (~1.6 GB) — tốc độ rất nhanh trên Apple Silicon, hỗ trợ `word_timestamps=True` trả về `start`, `end`, `probability` cho từng từ.
   - **LLM:** `Ollama` với model mặc định `qwen2.5:14b` (~9 GB) — chạy thoải mái cùng Whisper trên máy 32 GB RAM, khả năng xuất JSON theo schema và giải thích song ngữ Anh–Việt tốt. Giao diện cho phép chọn đổi sang model Ollama khác đã cài trên máy (ví dụ `qwen2.5:7b` nếu ưu tiên tốc độ).
3. **Ngôn ngữ phản hồi:** Mặc định giải thích lỗi bằng **tiếng Việt** kèm trích dẫn và câu sửa bằng **tiếng Anh**; có công tắc chuyển sang **100% tiếng Anh** ngay trước khi chấm (hoặc khi bấm Chấm lại).
4. **Công thức điểm tổng:** Điểm tổng được backend tính cố định từ 4 điểm thành phần để đảm bảo nhất quán toán học:
   - `overall = round(0.25 * pronunciation + 0.30 * grammar + 0.20 * vocabulary + 0.25 * fluency)`

---

### 5.2. Kiến trúc Luồng xử lý & Hợp đồng Dữ liệu (Pipeline & API Contract)

#### Luồng xử lý bất đồng bộ (Job Queue tuần tự)
1. **Tạo lượt đánh giá (`POST /api/evaluations`):**
   - Nhận `multipart/form-data` gồm file audio, `title` (tùy chọn; nếu bỏ trống backend tự đặt theo ngày giờ, ví dụ `"Practice 2026-12-03 22:15"`), `feedback_language` (`"vi"` | `"en"`, mặc định `"vi"`), `llm_model` (tùy chọn).
   - Backend kiểm tra định dạng & dung lượng (<= 50 MB), lưu file gốc vào `voice-evaluator/data/audio/{id}.{ext}` để phục vụ phát lại.
   - Tạo bản ghi trong SQLite với `status = "queued"`, đưa vào `asyncio.Queue` (chạy **tuần tự từng job một** để tránh tràn RAM khi load Whisper và Ollama cùng lúc), và trả ngay `evaluation_id` (`HTTP 202`).
2. **Theo dõi tiến trình (`GET /api/evaluations/{id}`):**
   - Frontend poll mỗi **1–1.5 giây** cho đến khi `status` đạt `"completed"` hoặc `"failed"`.
   - Chuỗi trạng thái: `queued` → `converting` → `transcribing` → `evaluating` → `completed` (hoặc `failed` kèm `error_message` rõ ràng).

#### Chi tiết 3 bước xử lý trong Worker
- **Bước 1 — `converting` (Chuẩn hóa âm thanh):**
  - Dùng `ffmpeg` chuyển file gốc thành file tạm `16kHz mono PCM WAV` và đọc thời lượng thực tế (`duration_sec`).
  - Nếu `duration_sec < 2.0` giây hoặc `duration_sec > 900` giây (15 phút), đánh dấu `failed` với thông báo cụ thể.
- **Bước 2 — `transcribing` (Nhận diện giọng nói & Tính chỉ số xác định):**
  - Chạy `mlx-whisper` với `language="en"` và `word_timestamps=True`.
  - Nếu transcript rỗng (audio im lặng/nhiễu), đánh dấu `failed` với thông báo `"Không phát hiện được giọng nói tiếng Anh rõ ràng trong audio"`.
  - Chuẩn hóa mảng `words`: `[{ index, word, start, end, probability }]`.
  - Backend tính toán bộ **chỉ số âm học & trôi chảy xác định (deterministic)**:
    - `wpm`: Tổng số từ chia cho thời gian nói tính bằng phút.
    - `pause_count` & `long_pauses`: Số khoảng lặng `> 1.0s` giữa 2 từ liên tiếp (kèm danh sách mốc thời gian).
    - `speech_ratio`: Tỷ lệ tổng thời lượng phát âm các từ trên `duration_sec`.
    - `filler_words`: Đếm tần suất các từ đệm phổ biến (`um`, `uh`, `er`, `ah`, `like`, `you know`, `actually`, `basically` trong ngữ cảnh đệm).
    - `avg_word_confidence`: Trung bình `probability` của tất cả từ (loại trừ dấu câu).
    - `low_confidence_words`: Danh sách các từ có `probability < 0.65` (tối đa 25 từ ưu tiên độ tự tin thấp nhất, bỏ qua dấu câu và từ nối 1 chữ cái như `"a"`, `"I"` trừ khi bị nuốt rõ), kèm `start`, `end`, `probability`.
- **Bước 3 — `evaluating` (Chấm điểm & Sửa lỗi bằng Ollama):**
  - Backend gửi request tới Ollama (`POST http://localhost:11434/api/chat`) với `stream: false`, `options: { temperature: 0.2, num_ctx: 8192 }` (đủ ngữ cảnh cho bài nói tới 15 phút), và tham số `format` là **JSON Schema** ràng buộc cấu trúc đầu ra.
  - Prompt cung cấp: `transcript_text`, bộ chỉ số `metrics` (`wpm`, `long_pauses`, `filler_words`, `avg_word_confidence`), `low_confidence_words`, và `feedback_language`.
  - Nguyên tắc bắt buộc trong prompt:
    - Mọi lỗi ngữ pháp phải trích dẫn chính xác cụm từ có trong `transcript_text`.
    - Mục `pronunciation_issues` **chỉ được phép** chọn từ nằm trong danh sách `low_confidence_words` do Whisper cung cấp (chống LLM tự bịa lỗi phát âm hay bịa timestamp).
    - Đánh giá khách quan cho người học trình độ trung cấp muốn giao tiếp công việc; không trừ điểm vô lý chỉ vì giọng có âm sắc Việt nếu từ vẫn nhận diện rõ.
  - Schema JSON đầu ra từ LLM:
    ```json
    {
      "scores": {
        "pronunciation": 0,
        "grammar": 0,
        "vocabulary": 0,
        "fluency": 0
      },
      "summary": {
        "overall_comment": "string",
        "strengths": ["string"],
        "improvements": ["string"]
      },
      "grammar_issues": [
        {
          "original": "string",
          "corrected": "string",
          "explanation": "string",
          "severity": "minor | moderate | major"
        }
      ],
      "pronunciation_issues": [
        {
          "word": "string",
          "timestamp": 0.0,
          "confidence": 0.0,
          "ipa": "string",
          "tip": "string"
        }
      ],
      "natural_phrasings": [
        {
          "original": "string",
          "improved": "string",
          "reason": "string"
        }
      ],
      "vocabulary_notes": [
        {
          "phrase": "string",
          "type": "good | upgrade",
          "suggestion": "string",
          "explanation": "string"
        }
      ]
    }
    ```
  - **Hậu xử lý & Khớp timestamp:**
    - Backend kiểm tra kiểu dữ liệu (Pydantic), kẹp điểm thành phần trong `[0, 100]`, và tự tính `score_overall` theo công thức trọng số.
    - Khớp `grammar_issues[].original` và `natural_phrasings[].original` vào mảng `words` (so khớp mờ không phân biệt hoa thường/dấu câu) để gắn `start_time`, `end_time` giúp click vào lỗi nhảy tới đúng đoạn audio.
    - Xác thực `pronunciation_issues` đối chiếu lại với `low_confidence_words` để đảm bảo timestamp và `confidence` khớp sự thật.
  - **Xử lý lỗi LLM:** Nếu Ollama trả về JSON hỏng hoặc thiếu trường, retry tự động **tối đa 1 lần** với thông báo lỗi schema. Nếu Ollama không chạy hoặc vẫn lỗi, chuyển job sang `failed` kèm hướng dẫn xử lý rõ ràng (ví dụ: *"Không kết nối được Ollama tại localhost:11434. Vui lòng bật Ollama và thử lại"*).

#### Các Endpoints bổ sung (Our Calls)
- `GET /api/health`: Kiểm tra trạng thái `ffmpeg`, `mlx-whisper`, và kết nối tới `Ollama` + danh sách model hiện có trên máy.
- `GET /api/evaluations`: Danh sách lịch sử bài đánh giá (hỗ trợ tìm kiếm theo `q` trong tiêu đề/transcript).
- `GET /api/evaluations/{id}`: Chi tiết đầy đủ của một bài đánh giá.
- `GET /api/evaluations/{id}/audio`: Stream file audio gốc hỗ trợ HTTP Range request (để tua audio mượt trên trình duyệt).
- `POST /api/evaluations/{id}/re-evaluate`: Chạy lại **chỉ Bước 3 (Ollama)** với `feedback_language` hoặc `llm_model` mới, tận dụng lại transcript & audio đã xử lý ở Bước 1–2.
- `DELETE /api/evaluations/{id}`: Xóa bản ghi trong SQLite và xóa file audio tương ứng trên ổ đĩa.

---

### 5.3. Lược đồ Cơ sở dữ liệu SQLite (`voice-evaluator/data/app.db`)

Bảng chính `evaluations`:
- `id` (TEXT, PK — UUID)
- `title` (TEXT)
- `audio_filename` (TEXT)
- `audio_path` (TEXT)
- `duration_sec` (REAL)
- `status` (TEXT: `queued` | `converting` | `transcribing` | `evaluating` | `completed` | `failed`)
- `error_message` (TEXT, nullable)
- `feedback_language` (TEXT: `vi` | `en`)
- `whisper_model` (TEXT)
- `llm_model` (TEXT)
- `transcript_text` (TEXT, nullable)
- `words_json` (TEXT, nullable)
- `metrics_json` (TEXT, nullable)
- `evaluation_json` (TEXT, nullable)
- `score_overall` (INTEGER, nullable)
- `score_pronunciation` (INTEGER, nullable)
- `score_grammar` (INTEGER, nullable)
- `score_vocabulary` (INTEGER, nullable)
- `score_fluency` (INTEGER, nullable)
- `created_at` (TEXT — ISO 8601 UTC)

---

### 5.4. Phác thảo Giao diện Người dùng (UI Sketch)

Ứng dụng có 3 màn hình chính điều hướng qua thanh header gọn nhẹ:

#### Màn hình 1: Đánh giá mới (Home)
```text
+-----------------------------------------------------------------------+
| Voice Evaluator   [Đánh giá mới]  [Lịch sử]   ● Local AI Ready (14B)  |
+-----------------------------------------------------------------------+
|                                                                       |
|   [ Thu âm trực tiếp ]    [ Tải file ghi âm ]                         |
|  +-----------------------------------------------------------------+  |
|  |         ( O )  Bắt đầu thu âm      00:00 / 15:00                |  |
|  |         ~~~~~~ sóng âm trực quan ~~~~~~                         |  |
|  |         [Nghe thử đoạn vừa thu]  [Thu lại]                      |  |
|  +-----------------------------------------------------------------+  |
|                                                                       |
|  Tiêu đề (tùy chọn): [ Họp standup sáng thứ 2                      ]  |
|  Ngôn ngữ giải thích: (● Tiếng Việt)  (○ English)                     |
|  Model LLM: [ qwen2.5:14b ▼ ]                                         |
|                                                                       |
|                    [  Phân tích & Chấm điểm  ]                        |
|                                                                       |
|  (Khi đang chạy)                                                      |
|  [✓] Chuẩn hóa âm thanh  ->  [●] Nhận diện giọng nói  ->  [ ] Chấm    |
+-----------------------------------------------------------------------+
```

#### Màn hình 2: Báo cáo Kết quả
```text
+-----------------------------------------------------------------------+
| <- Lịch sử   "Họp standup sáng thứ 2"   03/12/2026   [Chấm lại v]     |
+-----------------------------------------------------------------------+
|  +--------------+  Phát âm:    [=======---] 74                        |
|  |   Tổng: 76   |  Ngữ pháp:   [=======---] 75                        |
|  |    / 100     |  Từ vựng:    [========--] 80                        |
|  +--------------+  Trôi chảy:  [=======---] 75                        |
|  Tốc độ: 118 WPM | Thời lượng: 01:42 | Ngắt dài: 3 | Từ đệm: 4       |
+-----------------------------------------------------------------------+
|  [▶] 00:24 / 01:42  ───●──────────────────────────────────────        |
|                                                                       |
|  TRANSCRIPT TƯƠNG TÁC (Bấm vào từ để nghe lại)                        |
|  "Yesterday I [go to] the office and [discuss] about the new..."      |
|                └──đỏ                  └──vàng (0.48)                  |
+-----------------------------------------------------------------------+
|  [Ngữ pháp (3)]  [Phát âm (4)]  [Diễn đạt tự nhiên (3)]  [Từ vựng]    |
|  +-----------------------------------------------------------------+  |
|  | • "Yesterday I go to the office"  [▶ 00:04]  [Moderate]         |  |
|  |   -> Sửa: "Yesterday I went to the office"                      |  |
|  |   Giải thích: Dùng quá khứ đơn (went) vì có mốc "Yesterday".    |  |
|  +-----------------------------------------------------------------+  |
+-----------------------------------------------------------------------+
```

#### Màn hình 3: Lịch sử & Tiến bộ
```text
+-----------------------------------------------------------------------+
|  Xu hướng điểm theo thời gian                                         |
|  100 |                                          ● Tổng                |
|   75 |        ●─────────●──────────●───────────●                      |
|   50 |   ●                                                            |
|      +────────────────────────────────────────────────────────        |
|        25/11     28/11      30/11      02/12    03/12                 |
+-----------------------------------------------------------------------+
|  Tìm kiếm: [_________________________]                                |
|  • Họp standup sáng thứ 2      | 01:42 | 76/100 | [Xem] [Xóa]         |
|  • Self-talk: Weekend plan     | 02:15 | 72/100 | [Xem] [Xóa]         |
+-----------------------------------------------------------------------+
```

---

## 6. Phần để lại cho người triển khai (What's Left to the Builder)

- **Thiết kế trực quan chi tiết:** Bảng màu, typography, responsive layout trên màn hình hẹp, và lựa chọn thư viện biểu đồ nhẹ (ví dụ Recharts hoặc SVG thuần).
- **Tinh chỉnh chi tiết câu chữ Prompt cho Ollama:** Tối ưu system/user prompt để model bám sát JSON schema, nhận diện tốt ngữ cảnh tiếng Anh giao tiếp công việc và trả về giải thích ngắn gọn, dễ hiểu.
- **Tổ chức mã nguồn nội bộ:** Chia module trong `backend/` (router, worker queue, whisper service, ollama service, metrics calculator, database repository) và component trong `frontend/`.
- **Bộ kiểm thử tự động (Automated Tests):**
  - Unit test cho hàm tính chỉ số âm học/trôi chảy (`wpm`, `long_pauses`, `filler_words`, `low_confidence_words`).
  - Unit test cho bộ khớp timestamp lỗi vào danh sách từ và bộ parse/validate/retry JSON từ Ollama.
  - Integration test cho các API endpoints (với `mlx-whisper` và `Ollama` được mock).
  - Unit/component test cơ bản cho UI frontend nếu cần.
