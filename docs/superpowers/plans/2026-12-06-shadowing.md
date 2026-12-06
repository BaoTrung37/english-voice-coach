# Local Shadowing Feature Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mở rộng ứng dụng `voice-evaluator` với tính năng luyện **Shadowing** 100% local (tạo bài mẫu từ YouTube, đoạn văn qua Kokoro TTS/macOS `say`, hoặc file audio; luyện kết hợp từng câu/cả bài; chấm điểm đối chiếu từ khóa + phát âm + nhịp điệu).

**Architecture:** Mở rộng trực tiếp lên kiến trúc FastAPI + SQLite + `asyncio.Queue` tuần tự + React/Vite hiện có. Backend dùng chung hàng đợi `EvaluationWorker` trong `voice-evaluator/backend/` để xử lý tuần tự cả bài mẫu (`yt-dlp`/`Kokoro`/`mlx-whisper`) lẫn bản thu nhại (`ffmpeg` → `mlx-whisper` → `shadowing_aligner` xác định → `Ollama` chấm phát âm & nhịp điệu); Frontend thêm 2 màn hình `/shadowing` (thư viện & tạo bài mẫu) và `/shadowing/:id` (phòng luyện A–B loop, tốc độ `0.75x–1.25x`, Blind mode, Word Diff trực quan và nghe đối chiếu).

**Tech Stack:** Python 3.12 (`FastAPI`, `pydantic`, `httpx`, `mlx-whisper`, `yt-dlp`, `kokoro-onnx`, `soundfile`, `pytest`), `ffmpeg`/`ffprobe`, macOS `say` (fallback TTS), `Ollama` (`qwen2.5:14b`), `SQLite` (`PRAGMA foreign_keys = ON`), React 18 + TypeScript + `react-router-dom` + `vitest`.

**Spec:** `docs/superpowers/specs/2026-12-06-shadowing-design.md`

---

## Global Constraints

- **Tích hợp & Giữ ổn định hệ thống cũ:** Mở rộng trong `voice-evaluator/`; giữ nguyên 100% luồng đánh giá nói tự do & lịch sử hiện có (toàn bộ 25 backend tests & 4 frontend tests hiện tại phải tiếp tục pass); không đụng tới `sessions/`.
- **100% AI Local & Dùng chung hạ tầng:** Chạy trên macOS Apple Silicon (`arm64`, 32 GB RAM); dùng chung `voice-evaluator/data/app.db` (bật `PRAGMA foreign_keys = ON`) và chung hàng đợi tuần tự `asyncio.Queue` trong `EvaluationWorker`.
- **Lưu trữ & `.gitignore`:** Audio bài mẫu lưu ở `voice-evaluator/data/shadowing/materials/`, bản nhại ở `voice-evaluator/data/shadowing/attempts/`, model Kokoro ở `voice-evaluator/data/models/kokoro/` (đều nằm trong `voice-evaluator/data/` đã có trong `.gitignore`).
- **Giới hạn an toàn đầu vào:**
  - YouTube: chỉ chấp nhận URL YouTube (`youtube.com/watch?v=`, `youtu.be/`, `youtube.com/shorts/`); cắt tối đa `180.0s` (3 phút — nếu bỏ trống `end_sec` hoặc quá 180s, tự cắt `[start_sec, start_sec + 180]` và gắn `was_trimmed = True`); độ dài audio tối thiểu `2.0s`.
  - Đoạn văn: không rỗng, tối đa `600` từ và `4,000` ký tự.
  - File audio mẫu upload: `.mp3`, `.wav`, `.m4a`, `.webm`, `.ogg`, `<= 50 MB`, `2.0 <= duration_sec <= 300.0`.
  - Bản thu nhại của người dùng: `0.8 <= duration_sec <= 360.0` giây (cho phép câu ngắn 2–3 từ, trong khi `/api/evaluations` nói tự do vẫn giữ ngưỡng tối thiểu `2.0s`).
- **TTS Mặc định:** Kokoro local (`af_heart`, `am_michael`, `bf_emma`, `bm_george`), chèn khoảng nghỉ `0.35s` giữa các câu, tự động fallback về macOS `say` (`Samantha` / `Daniel`) nếu thiếu `kokoro-v1.0.onnx` hoặc `voices-v1.0.bin`.
- **Chấm điểm Shadowing:** `score_accuracy = round(max(0.0, 1.0 - wer) * 100)` tính xác định từ `word_diff`; `score_overall = round(0.40 * accuracy + 0.35 * pronunciation + 0.25 * rhythm_fluency)`; Ollama dùng `options: {"temperature": 0.2, "num_ctx": 8192}`, ép JSON Schema qua `format`, retry tối đa `1` lần.
- **Startup Recovery:** `mark_stale_jobs_failed()` phải xử lý cả job kẹt ở `shadowing_materials` và `shadowing_attempts`.

## Review Focus

1. **Link YouTube sai định dạng hoặc video > 3 phút bỏ trống `end_sec`:** Từ chối URL không hợp lệ với HTTP `400`; khi khoảng thời gian vượt `180s` hoặc bỏ trống `end_sec`, tự cắt `[start_sec, start_sec + 180]` và gán `was_trimmed = True` *(tested in Task 3 & Task 5)*.
2. **Thiếu file model Kokoro trên máy:** `tts_service` tự động fallback mượt sang macOS `say` (không crash bài tạo từ đoạn văn) và `/api/health` báo `tts_engine: "macos_say"` *(tested in Task 3 & Task 5)*.
3. **Bản thu nhại câu ngắn (`0.8s–1.9s`):** Worker Shadowing dùng `min_duration_sec=0.8` để chấm bình thường, trong khi `/api/evaluations` nói tự do vẫn từ chối `< 2.0s` *(tested in Task 3 & Task 5)*.
4. **Word diff gặp dấu câu, chữ viết tắt (`don't`, `I'm`) hoặc đọc thừa từ đệm, và Ollama bịa lỗi phát âm:** `score_accuracy` luôn kẹp `[0, 100]` không chia cho 0, và `shadowing_ollama` lọc bỏ mọi `pronunciation_tips` bịa cho từ đọc đúng với confidence `>= 0.65` *(tested in Task 2 & Task 4)*.
5. **Server tắt ngang khi job Shadowing đang chạy dở, hoặc xóa bài mẫu có nhiều attempts:** Startup hook đặt lại toàn bộ job kẹt ở cả 2 bảng thành `failed`, và `DELETE /api/shadowing/materials/{id}` xóa cascade DB lẫn toàn bộ file audio mẫu + audio attempts trên ổ đĩa *(tested in Task 1 & Task 5)*.

---

## File Structure

- `voice-evaluator/backend/requirements.txt` — Bổ sung `yt-dlp`, `kokoro-onnx`, `soundfile`.
- `voice-evaluator/setup.sh` — Bổ sung tải model Kokoro (`kokoro-v1.0.onnx`, `voices-v1.0.bin`) về `data/models/kokoro/` (có fallback cảnh báo nhẹ nếu offline).
- `voice-evaluator/backend/app/config.py` — Thêm `shadowing_materials_dir`, `shadowing_attempts_dir`, `kokoro_models_dir` vào `Settings`.
- `voice-evaluator/backend/app/models.py` — Mở rộng `HealthResponse` thêm `yt_dlp_available: bool = False`, `tts_engine: str = "none"`.
- `voice-evaluator/backend/app/shadowing_models.py` — Enum & Pydantic schemas cho `shadowing_materials`, `shadowing_attempts`, `WordDiffItem`, `ShadowingFeedback`, và requests.
- `voice-evaluator/backend/app/shadowing_db.py` — `ShadowingRepository` quản lý 2 bảng SQLite (`PRAGMA foreign_keys = ON`) + `mark_stale_jobs_failed()`.
- `voice-evaluator/backend/app/services/shadowing_aligner.py` — Tách câu từ text/Whisper `WordItem`, căn chỉnh `word_diff`, tính `score_accuracy` (`WER`) & `score_overall`.
- `voice-evaluator/backend/app/services/audio.py` — Thêm tham số tùy chọn `min_duration_sec` / `max_duration_sec` vào `convert_to_wav_and_probe`.
- `voice-evaluator/backend/app/services/youtube_service.py` — Kiểm tra URL YouTube, tính cửa sổ cắt tối đa `180s`, trích audio bằng `yt-dlp` + `ffmpeg`.
- `voice-evaluator/backend/app/services/tts_service.py` — Nhận diện `kokoro` vs `macos_say` và tổng hợp audio từng câu chèn nghỉ `0.35s`.
- `voice-evaluator/backend/app/services/shadowing_ollama.py` — Chấm điểm `pronunciation` + `rhythm_fluency` qua Ollama JSON Schema & lọc chống bịa tip.
- `voice-evaluator/backend/app/worker.py` — Mở rộng `EvaluationWorker` xử lý tuần tự thêm `_ShadowingMaterialJob` và `_ShadowingAttemptJob`.
- `voice-evaluator/backend/app/shadowing_routes.py` — FastAPI `APIRouter` chứa 13 endpoints `/api/shadowing/*`.
- `voice-evaluator/backend/app/main.py` — Kết nối `ShadowingRepository`, `mark_stale_jobs_failed()`, router Shadowing, và mở rộng `/api/health`.
- `voice-evaluator/backend/tests/test_shadowing_db.py`, `test_shadowing_aligner.py`, `test_youtube_and_tts.py`, `test_shadowing_ollama.py`, `test_shadowing_api.py` — Bộ test backend đầy đủ cho Shadowing.
- `voice-evaluator/frontend/src/types/evaluation.ts` — Bổ sung `yt_dlp_available?` và `tts_engine?` vào `HealthResponse`.
- `voice-evaluator/frontend/src/types/shadowing.ts` — TypeScript interfaces khớp 1-1 với `shadowing_models.py`.
- `voice-evaluator/frontend/src/api/shadowingClient.ts` — HTTP client cho toàn bộ `/api/shadowing/*`.
- `voice-evaluator/frontend/src/components/Header.tsx` — Thêm tab điều hướng `Shadowing` (`/shadowing`).
- `voice-evaluator/frontend/src/pages/ShadowingLibraryPage.tsx` — Màn hình tạo bài mẫu (YouTube / Đoạn văn / File Audio) và thư viện bài mẫu.
- `voice-evaluator/frontend/src/components/ShadowingPlayer.tsx` — Trình phát mẫu (từng câu / cả bài, tốc độ, Loop câu, Blind mode, sửa text câu mẫu).
- `voice-evaluator/frontend/src/components/ShadowingResultPanel.tsx` — Điểm 3 trụ cột, so sánh `WPM`, Word Diff tô màu, nghe đối chiếu Mẫu vs Bạn, mẹo phát âm/nhịp điệu.
- `voice-evaluator/frontend/src/pages/ShadowingPracticePage.tsx` — Màn hình `/shadowing/:id` tích hợp `ShadowingPlayer`, `AudioRecorder`, `ShadowingResultPanel` và lịch sử lần nhại.
- `voice-evaluator/frontend/src/App.tsx` & `voice-evaluator/frontend/src/index.css` — Thêm routes `/shadowing`, `/shadowing/:id` và CSS đồng bộ.
- `voice-evaluator/frontend/src/pages/ShadowingLibraryPage.test.tsx` & `ShadowingPracticePage.test.tsx` — Vitest component/page tests.

---

### Task 1: Config, Dependencies, Shadowing Models & SQLite Repository

**Files:**
- Modify: `voice-evaluator/backend/requirements.txt`
- Modify: `voice-evaluator/setup.sh`
- Modify: `voice-evaluator/backend/app/config.py:1-23`
- Modify: `voice-evaluator/backend/app/models.py:144-151`
- Create: `voice-evaluator/backend/app/shadowing_models.py`
- Create: `voice-evaluator/backend/app/shadowing_db.py`
- Test: `voice-evaluator/backend/tests/test_shadowing_db.py`

**Interfaces:**
- Consumes: `WordItem`, `AcousticMetrics`, `FeedbackLanguage` từ `app.models`.
- Produces:
  - `Settings` với `shadowing_materials_dir`, `shadowing_attempts_dir`, `kokoro_models_dir`.
  - `HealthResponse` bổ sung `yt_dlp_available: bool = False`, `tts_engine: str = "none"`.
  - `ShadowingSourceType`, `ShadowingMaterialStatus`, `ShadowingAttemptStatus`, `WordDiffStatus`, `ShadowingSentence`, `WordDiffItem`, `ShadowingSummary`, `ShadowingPronunciationTip`, `ShadowingRhythmFeedback`, `ShadowingFeedback`, `ShadowingMaterialRecord`, `ShadowingMaterialListItem`, `ShadowingAttemptRecord`, `ShadowingAttemptListItem`, `CreateYouTubeMaterialRequest`, `CreateTextMaterialRequest`, `UpdateSentenceRequest`.
  - `ShadowingRepository(db_path: Path)` với `init_db()`, `create_material(...)`, `get_material(material_id)`, `list_materials()`, `update_material_status(...)`, `save_material_ready(...)`, `update_sentence_text(...)`, `delete_material(material_id) -> list[str]` (trả danh sách đường dẫn audio để xóa trên ổ đĩa), `create_attempt(...)`, `get_attempt(attempt_id)`, `list_attempts(material_id)`, `update_attempt_status(...)`, `save_attempt_transcription(...)`, `save_attempt_evaluation(...)`, `delete_attempt(attempt_id) -> str | None`, `mark_stale_jobs_failed() -> int`.

- [ ] **Step 1: Cập nhật `requirements.txt`, `setup.sh`, `config.py`, và `HealthResponse` trong `models.py`**
  - Thêm `yt-dlp>=2025.1.0`, `kokoro-onnx>=0.4.0`, `soundfile>=0.12.1` vào `requirements.txt`.
  - Cập nhật `setup.sh` thêm bước tải `kokoro-v1.0.onnx` và `voices-v1.0.bin` về `$SCRIPT_DIR/data/models/kokoro/` nếu chưa có (nếu curl thất bại thì in cảnh báo fallback macOS `say` chứ không `exit 1`).
  - Trong `config.py`: thêm `shadowing_materials_dir`, `shadowing_attempts_dir`, `kokoro_models_dir` và tạo chúng trong `ensure_dirs()`.
  - Trong `models.py`: thêm `yt_dlp_available: bool = False`, `tts_engine: str = "none"` vào `HealthResponse`.

- [ ] **Step 2: Viết failing tests trong `voice-evaluator/backend/tests/test_shadowing_db.py`**

```python
from pathlib import Path
from app.models import AcousticMetrics, FeedbackLanguage, WordItem
from app.shadowing_db import ShadowingRepository
from app.shadowing_models import (
    ShadowingAttemptStatus,
    ShadowingFeedback,
    ShadowingMaterialStatus,
    ShadowingRhythmFeedback,
    ShadowingSentence,
    ShadowingSourceType,
    ShadowingSummary,
    WordDiffItem,
)

def test_material_attempt_crud_sentence_update_and_cascade_delete(tmp_path: Path):
    repo = ShadowingRepository(tmp_path / "app.db")
    repo.init_db()
    mat = repo.create_material(
        material_id="mat-1",
        title="Standup Clip",
        source_type=ShadowingSourceType.youtube,
        source_url="https://youtube.com/watch?v=abc",
        voice_id=None,
        audio_path=str(tmp_path / "mat-1.wav"),
    )
    assert mat.status == ShadowingMaterialStatus.queued

    sentences = [
        ShadowingSentence(index=0, text="Hello team.", start=0.0, end=1.2, words=[
            WordItem(index=0, word="Hello", start=0.0, end=0.5, probability=0.95),
            WordItem(index=1, word="team.", start=0.6, end=1.2, probability=0.92),
        ])
    ]
    repo.save_material_ready("mat-1", duration_sec=1.2, ref_wpm=100.0, was_trimmed=True, full_text="Hello team.", sentences=sentences)
    updated = repo.update_sentence_text("mat-1", 0, "Hello dev team.")
    assert updated is not None and updated.sentences[0].text == "Hello dev team."

    att = repo.create_attempt(
        attempt_id="att-1",
        material_id="mat-1",
        sentence_index=0,
        reference_text="Hello dev team.",
        ref_duration_sec=1.2,
        ref_wpm=100.0,
        audio_path=str(tmp_path / "att-1.webm"),
        feedback_language=FeedbackLanguage.vi,
        llm_model="qwen2.5:14b",
    )
    repo.save_attempt_transcription(
        "att-1",
        duration_sec=1.1,
        spoken_text="Hello dev team",
        words=[],
        word_diff=[WordDiffItem(ref_word="Hello", spoken_word="Hello", status="correct")],
        metrics=AcousticMetrics(wpm=110.0, pause_count=0, long_pauses=[], speech_ratio=0.9, filler_words={}, avg_word_confidence=0.95, low_confidence_words=[]),
    )
    fb = ShadowingFeedback(
        pronunciation_score=85,
        rhythm_fluency_score=88,
        summary=ShadowingSummary(overall_comment="Tốt", strengths=["Rõ"], improvements=[]),
        pronunciation_tips=[],
        rhythm_feedback=ShadowingRhythmFeedback(pace_comparison="good", comment="Ổn", tips=[]),
    )
    repo.save_attempt_evaluation("att-1", fb, score_overall=89, score_accuracy=95)

    items = repo.list_materials()
    assert len(items) == 1 and items[0].attempt_count == 1 and items[0].best_score == 89

    paths_to_remove = repo.delete_material("mat-1")
    assert set(paths_to_remove) == {str(tmp_path / "mat-1.wav"), str(tmp_path / "att-1.webm")}
    assert repo.get_material("mat-1") is None
    assert repo.get_attempt("att-1") is None


def test_mark_stale_shadowing_jobs_failed(tmp_path: Path):
    repo = ShadowingRepository(tmp_path / "app.db")
    repo.init_db()
    repo.create_material("m1", "M1", ShadowingSourceType.text, None, "af_heart", str(tmp_path / "m1.wav"))
    repo.update_material_status("m1", ShadowingMaterialStatus.synthesizing)
    repo.create_material("m2", "M2", ShadowingSourceType.text, None, "af_heart", str(tmp_path / "m2.wav"))
    repo.update_material_status("m2", ShadowingMaterialStatus.ready)
    repo.create_attempt("a1", "m2", None, "Hi", 1.0, 100.0, str(tmp_path / "a1.wav"), FeedbackLanguage.vi, "qwen2.5:14b")
    repo.update_attempt_status("a1", ShadowingAttemptStatus.evaluating)

    changed = repo.mark_stale_jobs_failed()
    assert changed == 2
    assert repo.get_material("m1").status == ShadowingMaterialStatus.failed
    assert repo.get_material("m2").status == ShadowingMaterialStatus.ready
    assert repo.get_attempt("a1").status == ShadowingAttemptStatus.failed
```

- [ ] **Step 3: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_db.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app.shadowing_models'`).

- [ ] **Step 4: Implement `shadowing_models.py` và `shadowing_db.py`**
  - `shadowing_models.py`: Định nghĩa các Enum (`ShadowingSourceType`, `ShadowingMaterialStatus`, `ShadowingAttemptStatus`) và Pydantic models đúng schema Spec mục 5.2 & 5.3.
  - `shadowing_db.py`: Bật `conn.execute("PRAGMA foreign_keys = ON")` trong `_connect()`, tạo 2 bảng `shadowing_materials` và `shadowing_attempts` (+ index `created_at DESC`, `material_id`), implement đầy đủ CRUD, tổng hợp `attempt_count`/`best_score`, `delete_material` trả danh sách `audio_path` của material và toàn bộ attempts để caller xóa file trên đĩa.

- [ ] **Step 5: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_db.py voice-evaluator/backend/tests/test_db.py -v`
  - Expected: Tất cả pass.
  - Commit:
    ```bash
    git add voice-evaluator/backend/requirements.txt voice-evaluator/setup.sh voice-evaluator/backend/app/config.py voice-evaluator/backend/app/models.py voice-evaluator/backend/app/shadowing_models.py voice-evaluator/backend/app/shadowing_db.py voice-evaluator/backend/tests/test_shadowing_db.py
    git commit -m "feat(shadowing): add config, models and SQLite repository"
    ```

---

### Task 2: Sentence Segmentation, Word-Level Alignment (`word_diff`) & Accuracy Math

**Files:**
- Create: `voice-evaluator/backend/app/services/shadowing_aligner.py`
- Test: `voice-evaluator/backend/tests/test_shadowing_aligner.py`

**Interfaces:**
- Consumes: `WordItem` (`app.models`), `ShadowingSentence`, `WordDiffItem` (`app.shadowing_models`).
- Produces:
  - `ShadowingValidationError(Exception)`
  - `MAX_TEXT_WORDS = 600`, `MAX_TEXT_CHARS = 4000`
  - `segment_text_into_sentences(text: str) -> list[str]`
  - `segment_words_into_sentences(words: list[WordItem]) -> list[ShadowingSentence]`
  - `align_shadowing_words(reference_text: str, spoken_words: list[WordItem]) -> tuple[list[WordDiffItem], int]`
  - `compute_shadowing_overall_score(accuracy: int, pronunciation: int, rhythm_fluency: int) -> int`

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/backend/tests/test_shadowing_aligner.py`**

```python
import pytest
from app.models import WordItem
from app.services.shadowing_aligner import (
    ShadowingValidationError,
    align_shadowing_words,
    compute_shadowing_overall_score,
    segment_text_into_sentences,
    segment_words_into_sentences,
)


def test_segment_text_into_sentences_bounds_and_abbreviations():
    with pytest.raises(ShadowingValidationError):
        segment_text_into_sentences("   ")
    with pytest.raises(ShadowingValidationError, match="600"):
        segment_text_into_sentences(" ".join(["word"] * 601))

    sentences = segment_text_into_sentences("Dr. Smith went home. Did he call Mr. Lee? Yes!")
    assert sentences == ["Dr. Smith went home.", "Did he call Mr. Lee?", "Yes!"]


def test_segment_words_into_sentences_punctuation_and_long_pause():
    words = [
        WordItem(index=0, word="Hello", start=0.0, end=0.4, probability=0.9),
        WordItem(index=1, word="world.", start=0.5, end=0.9, probability=0.9),
        *[WordItem(index=i + 2, word=f"w{i}", start=1.0 + i * 0.2, end=1.15 + i * 0.2, probability=0.9) for i in range(12)],
        WordItem(index=14, word="afterpause", start=5.0, end=5.4, probability=0.9),
    ]
    sentences = segment_words_into_sentences(words)
    assert len(sentences) == 3
    assert sentences[0].text == "Hello world."
    assert sentences[0].start == 0.0 and sentences[0].end == 0.9
    assert sentences[2].text == "afterpause"


def test_align_shadowing_words_diff_types_contractions_and_wer_clamping():
    spoken = [
        WordItem(index=0, word="I", start=0.1, end=0.2, probability=0.95),
        WordItem(index=1, word="don't", start=0.25, end=0.5, probability=0.90),
        WordItem(index=2, word="um", start=0.55, end=0.7, probability=0.80),
        WordItem(index=3, word="like", start=0.75, end=1.0, probability=0.55),
        WordItem(index=4, word="apples", start=1.05, end=1.5, probability=0.91),
    ]
    diff, accuracy = align_shadowing_words("I don't really like bananas.", spoken)
    statuses = [d.status for d in diff]
    assert "correct" in statuses
    assert "extra" in statuses      # "um"
    assert "missed" in statuses     # "really"
    assert "substituted" in statuses  # "bananas" vs "apples"
    assert 0 <= accuracy <= 100

    # Heavy extra words clamp accuracy at 0 rather than negative
    noisy = [WordItem(index=i, word="uh", start=i * 0.2, end=i * 0.2 + 0.1, probability=0.9) for i in range(10)]
    _, clamped_acc = align_shadowing_words("Hello", noisy)
    assert clamped_acc == 0


def test_compute_shadowing_overall_score():
    assert compute_shadowing_overall_score(88, 80, 81) == 83
    assert compute_shadowing_overall_score(120, -5, 100) == 65
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_aligner.py -v`
  - Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `shadowing_aligner.py`**
  - `segment_text_into_sentences`: kiểm tra text không rỗng, `<= 4000` ký tự, `<= 600` từ; tách câu tại `.`, `?`, `!` bỏ qua các viết tắt phổ biến (`Mr.`, `Mrs.`, `Ms.`, `Dr.`, `Prof.`, `U.S.`, `e.g.`, `i.e.`).
  - `segment_words_into_sentences`: gom `WordItem` thành câu khi gặp dấu `.`/`?`/`!`, hoặc khi khoảng lặng tới từ kế tiếp `> 1.2s` và câu đã có `>= 12` từ, hoặc khi câu đạt `28` từ.
  - `align_shadowing_words`: chuẩn hóa chữ thường, giữ nháy đơn nội từ (`don't`, `i'm`), bỏ dấu câu rìa; dùng `difflib.SequenceMatcher` đối chiếu `ref_tokens` với `spoken_tokens` để tạo `WordDiffItem` (`correct`, `substituted`, `missed`, `extra`), gắn `start`, `end`, `confidence` từ `spoken_words`; tính `wer = (substitutions + deletions + insertions) / max(1, len(ref_tokens))`, `accuracy = round(max(0.0, min(1.0, 1.0 - wer)) * 100)`.
  - `compute_shadowing_overall_score`: kẹp `[0, 100]`, trả `round(0.40 * a + 0.35 * p + 0.25 * r)`.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_aligner.py -v`
  - Expected: `4 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/services/shadowing_aligner.py voice-evaluator/backend/tests/test_shadowing_aligner.py
    git commit -m "feat(shadowing): add sentence segmenter and deterministic word aligner"
    ```

---

### Task 3: Audio Duration Flexibility, YouTube Extractor (`yt-dlp`) & Local TTS (`Kokoro` + macOS `say`)

**Files:**
- Modify: `voice-evaluator/backend/app/services/audio.py:47-96`
- Create: `voice-evaluator/backend/app/services/youtube_service.py`
- Create: `voice-evaluator/backend/app/services/tts_service.py`
- Test: `voice-evaluator/backend/tests/test_youtube_and_tts.py`

**Interfaces:**
- Consumes: `AudioValidationError`, `convert_to_wav_and_probe` (`app.services.audio`), `ShadowingSentence`, `WordItem`.
- Produces:
  - `convert_to_wav_and_probe(input_path: Path, output_wav_path: Path, min_duration_sec: float = MIN_DURATION_SEC, max_duration_sec: float = MAX_DURATION_SEC) -> float`
  - `YouTubeError(Exception)`, `MAX_YOUTUBE_CLIP_SEC = 180.0`, `validate_youtube_url(url: str) -> str`, `resolve_clip_window(start_sec: float, end_sec: float | None, video_duration: float | None) -> tuple[float, float, bool]`, `download_youtube_audio(url: str, dest_dir: Path, material_id: str, start_sec: float = 0.0, end_sec: float | None = None) -> tuple[Path, float, bool, str | None]`
  - `TTSError(Exception)`, `KOKORO_VOICES = {"af_heart", "am_michael", "bf_emma", "bm_george"}`, `detect_tts_engine(kokoro_dir: Path) -> Literal["kokoro", "macos_say", "none"]`, `synthesize_sentences_audio(sentences: list[str], voice_id: str, output_wav_path: Path, kokoro_dir: Path) -> tuple[list[ShadowingSentence], float, float]`

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/backend/tests/test_youtube_and_tts.py`**

```python
from pathlib import Path
from unittest.mock import MagicMock
import wave
import pytest
from app.services.audio import AudioValidationError, convert_to_wav_and_probe
from app.services.tts_service import detect_tts_engine, synthesize_sentences_audio
from app.services.youtube_service import YouTubeError, resolve_clip_window, validate_youtube_url


def test_convert_to_wav_allows_short_shadowing_clip_when_overridden(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("app.services.audio.subprocess.run", lambda *a, **kw: MagicMock(returncode=0, stdout="0.9\n", stderr=""))
    assert convert_to_wav_and_probe(tmp_path / "a.webm", tmp_path / "a.wav", min_duration_sec=0.8) == pytest.approx(0.9)
    with pytest.raises(AudioValidationError):
        convert_to_wav_and_probe(tmp_path / "a.webm", tmp_path / "a.wav")


def test_youtube_url_validation_and_trim_window():
    assert "youtube.com" in validate_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert "youtu.be" in validate_youtube_url("https://youtu.be/dQw4w9WgXcQ")
    assert "shorts" in validate_youtube_url("https://youtube.com/shorts/abc123")
    with pytest.raises(YouTubeError):
        validate_youtube_url("https://vimeo.com/12345")

    start, end, trimmed = resolve_clip_window(start_sec=10.0, end_sec=None, video_duration=600.0)
    assert (start, end, trimmed) == (10.0, 190.0, True)

    start2, end2, trimmed2 = resolve_clip_window(start_sec=0.0, end_sec=90.0, video_duration=120.0)
    assert (start2, end2, trimmed2) == (0.0, 90.0, False)


def test_detect_tts_engine_and_macos_say_fallback_timestamps(monkeypatch, tmp_path: Path):
    kokoro_dir = tmp_path / "kokoro"
    assert detect_tts_engine(kokoro_dir) in ("macos_say", "none")

    kokoro_dir.mkdir()
    (kokoro_dir / "kokoro-v1.0.onnx").write_bytes(b"onnx")
    (kokoro_dir / "voices-v1.0.bin").write_bytes(b"bin")
    assert detect_tts_engine(kokoro_dir) == "kokoro"

    empty_dir = tmp_path / "empty_kokoro"
    monkeypatch.setattr("app.services.tts_service.shutil.which", lambda name: "/usr/bin/say" if name == "say" else None)
    assert detect_tts_engine(empty_dir) == "macos_say"

    def fake_say(sentence: str, voice_id: str, out_wav: Path) -> None:
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 16000)  # 1.0s audio per sentence

    monkeypatch.setattr("app.services.tts_service._render_macos_say_wav", fake_say)
    out_wav = tmp_path / "combined.wav"
    built, total_dur, ref_wpm = synthesize_sentences_audio(["First sentence.", "Second sentence."], "af_heart", out_wav, empty_dir)
    assert len(built) == 2
    assert built[0].start == pytest.approx(0.0)
    assert built[0].end == pytest.approx(1.0)
    assert built[1].start == pytest.approx(1.35, abs=0.02)
    assert total_dur == pytest.approx(2.35, abs=0.02)
    assert ref_wpm > 0
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_youtube_and_tts.py -v`
  - Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Cập nhật `audio.py` và Implement `youtube_service.py`, `tts_service.py`**
  - `audio.py`: Thêm `min_duration_sec: float = MIN_DURATION_SEC`, `max_duration_sec: float = MAX_DURATION_SEC` vào `convert_to_wav_and_probe` (giữ nguyên mặc định để chế độ nói tự do không đổi).
  - `youtube_service.py`: Validate host YouTube (`youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtu.be`), dùng `yt-dlp --dump-single-json --no-playlist` lấy metadata (`title`, `duration`), gọi `resolve_clip_window` cắt tối đa `180.0s`, dùng `yt-dlp` tải audio rồi cắt + chuyển `16kHz mono PCM WAV` qua `ffmpeg -ss <start> -t <len>` (kiểm tra `>= 2.0s`).
  - `tts_service.py`: Kiểm tra `kokoro-v1.0.onnx` & `voices-v1.0.bin` trong `kokoro_dir`. Nếu có dùng `kokoro_onnx.Kokoro` + `soundfile` (resample về 16kHz mono WAV), ngược lại dùng macOS `say -v <Samantha|Daniel> -o <tmp.aiff>` + `ffmpeg` chuyển 16kHz mono WAV. Ghép tất cả câu kèm `0.35s` khoảng lặng giữa các câu thành 1 file WAV, trả `(sentences, total_duration, ref_wpm)`.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_youtube_and_tts.py voice-evaluator/backend/tests/test_audio_and_metrics.py -v`
  - Expected: Tất cả pass.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/services/audio.py voice-evaluator/backend/app/services/youtube_service.py voice-evaluator/backend/app/services/tts_service.py voice-evaluator/backend/tests/test_youtube_and_tts.py
    git commit -m "feat(shadowing): add YouTube extractor, Kokoro/say TTS and min-duration option"
    ```

---

### Task 4: Ollama Shadowing Evaluator (`pronunciation` & `rhythm_fluency`)

**Files:**
- Create: `voice-evaluator/backend/app/services/shadowing_ollama.py`
- Test: `voice-evaluator/backend/tests/test_shadowing_ollama.py`

**Interfaces:**
- Consumes: `AcousticMetrics`, `FeedbackLanguage` (`app.models`), `WordDiffItem`, `ShadowingFeedback` (`app.shadowing_models`), `OllamaUnavailableError`, `OllamaResponseError` (`app.services.ollama_service`).
- Produces: `evaluate_shadowing_attempt(reference_text: str, spoken_text: str, word_diff: list[WordDiffItem], metrics: AcousticMetrics, ref_wpm: float, ref_duration_sec: float, user_duration_sec: float, feedback_language: FeedbackLanguage, llm_model: str, base_url: str) -> ShadowingFeedback`.

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/backend/tests/test_shadowing_ollama.py`**

```python
import json
import httpx
import pytest
from app.models import AcousticMetrics, FeedbackLanguage, LowConfidenceWord
from app.services.ollama_service import OllamaResponseError, OllamaUnavailableError
from app.services.shadowing_ollama import evaluate_shadowing_attempt
from app.shadowing_models import WordDiffItem


def _sample_inputs():
    diff = [
        WordDiffItem(ref_word="Right", spoken_word="Right", status="correct", confidence=0.95),
        WordDiffItem(ref_word="spiked", spoken_word="spike", status="substituted", start=0.5, end=0.9, confidence=0.51),
    ]
    metrics = AcousticMetrics(
        wpm=112.0,
        pause_count=0,
        long_pauses=[],
        speech_ratio=0.85,
        filler_words={},
        avg_word_confidence=0.73,
        low_confidence_words=[LowConfidenceWord(word="spiked", start=0.5, end=0.9, probability=0.51)],
    )
    return diff, metrics


def test_evaluate_shadowing_grounds_tips_and_retries_once(monkeypatch):
    diff, metrics = _sample_inputs()
    payload = {
        "pronunciation_score": 82,
        "rhythm_fluency_score": 85,
        "summary": {"overall_comment": "Khá tốt", "strengths": ["Rõ ràng"], "improvements": ["Âm cuối"]},
        "pronunciation_tips": [
            {"word": "spiked", "ipa": "/spaɪkt/", "issue_type": "mispronounced", "tip": "Bật âm /kt/"},
            {"word": "Right", "ipa": "/raɪt/", "issue_type": "low_confidence", "tip": "Fake tip"},
        ],
        "rhythm_feedback": {"pace_comparison": "good", "comment": "Tốc độ khớp mẫu", "tips": ["Nối âm"]},
    }
    calls = []
    responses = [{"message": {"content": "invalid json"}}, {"message": {"content": json.dumps(payload)}}]

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, url, json=None, timeout=None):
            calls.append(json)
            return httpx.Response(200, json=responses[len(calls) - 1], request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", FakeClient)
    fb = evaluate_shadowing_attempt("Right spiked", "Right spike", diff, metrics, 120.0, 1.2, 1.3, FeedbackLanguage.vi, "qwen2.5:14b", "http://localhost:11434")
    assert len(calls) == 2
    assert calls[0]["options"]["num_ctx"] == 8192
    # "Right" was spoken correctly with confidence 0.95 -> stripped by grounding filter
    assert [t.word for t in fb.pronunciation_tips] == ["spiked"]


def test_evaluate_shadowing_errors(monkeypatch):
    diff, metrics = _sample_inputs()

    class BrokenClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, url, json=None, timeout=None):
            return httpx.Response(200, json={"message": {"content": "bad"}}, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", BrokenClient)
    with pytest.raises(OllamaResponseError):
        evaluate_shadowing_attempt("Right spiked", "Right spike", diff, metrics, 120.0, 1.2, 1.3, FeedbackLanguage.en, "qwen2.5:14b", "http://localhost:11434")

    class OfflineClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, url, json=None, timeout=None):
            raise httpx.ConnectError("refused")

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", OfflineClient)
    with pytest.raises(OllamaUnavailableError, match="localhost:11434"):
        evaluate_shadowing_attempt("Right spiked", "Right spike", diff, metrics, 120.0, 1.2, 1.3, FeedbackLanguage.vi, "qwen2.5:14b", "http://localhost:11434")
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_ollama.py -v`
  - Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `shadowing_ollama.py`**
  - Gọi `POST {base_url}/api/chat` với `stream: False`, `options: {"temperature": 0.2, "num_ctx": 8192}`, `format: ShadowingFeedback.model_json_schema()`, retry tối đa `1` lần nếu JSON/schema lỗi.
  - Grounding `pronunciation_tips`: chỉ giữ tip có từ nằm trong tập các từ `substituted` / `missed` hoặc có `confidence < 0.65` trong `word_diff` / `metrics.low_confidence_words`. Kẹp `pronunciation_score` và `rhythm_fluency_score` vào `[0, 100]`.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_ollama.py -v`
  - Expected: `2 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/services/shadowing_ollama.py voice-evaluator/backend/tests/test_shadowing_ollama.py
    git commit -m "feat(shadowing): add Ollama evaluator for pronunciation and rhythm"
    ```

---

### Task 5: Shared Sequential Worker Extension & FastAPI `/api/shadowing/*` Router

**Files:**
- Modify: `voice-evaluator/backend/app/worker.py`
- Create: `voice-evaluator/backend/app/shadowing_routes.py`
- Modify: `voice-evaluator/backend/app/main.py`
- Test: `voice-evaluator/backend/tests/test_shadowing_api.py`

**Interfaces:**
- Consumes: `ShadowingRepository` (Task 1), `shadowing_aligner.py` (Task 2), `youtube_service.py` & `tts_service.py` (Task 3), `shadowing_ollama.py` (Task 4), `_save_validated_upload` & `_resolve_media_type` (`app.main`).
- Produces:
  - `EvaluationWorker(..., shadowing_repo: ShadowingRepository | None = None)` với `enqueue_shadowing_material(material_id: str)` và `enqueue_shadowing_attempt(attempt_id: str)`.
  - `create_shadowing_router(repo, worker, settings) -> APIRouter` với đủ 13 endpoints `/api/shadowing/*`.
  - `GET /api/health` trả thêm `yt_dlp_available` và `tts_engine`.

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/backend/tests/test_shadowing_api.py`**

```python
from pathlib import Path
import time
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.models import WordItem
from app.services.whisper_service import TranscriptResult
from app.shadowing_models import (
    ShadowingFeedback,
    ShadowingRhythmFeedback,
    ShadowingSentence,
    ShadowingSummary,
)


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        audio_dir=tmp_path / "audio",
        db_path=tmp_path / "app.db",
        shadowing_materials_dir=tmp_path / "shadowing" / "materials",
        shadowing_attempts_dir=tmp_path / "shadowing" / "attempts",
        kokoro_models_dir=tmp_path / "models" / "kokoro",
    )


def test_shadowing_text_material_sentence_edit_short_attempt_range_and_delete(monkeypatch, tmp_path: Path):
    def fake_tts(sentences, voice_id, out_wav: Path, kokoro_dir):
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        out_wav.write_bytes(b"RIFF0123456789")
        return ([ShadowingSentence(index=0, text=sentences[0], start=0.0, end=1.0, words=[])], 1.0, 120.0)

    monkeypatch.setattr("app.worker.synthesize_sentences_audio", fake_tts)
    monkeypatch.setattr("app.worker.convert_to_wav_and_probe", lambda src, dst, **kw: (dst.write_bytes(b"RIFF"), 0.9)[1])
    monkeypatch.setattr(
        "app.worker.transcribe_audio",
        lambda wav, model: TranscriptResult(
            text="Hello team",
            words=[
                WordItem(index=0, word="Hello", start=0.1, end=0.4, probability=0.95),
                WordItem(index=1, word="team", start=0.45, end=0.85, probability=0.90),
            ],
        ),
    )
    monkeypatch.setattr(
        "app.worker.evaluate_shadowing_attempt",
        lambda *a, **kw: ShadowingFeedback(
            pronunciation_score=85,
            rhythm_fluency_score=88,
            summary=ShadowingSummary(overall_comment="Good", strengths=["Clear"], improvements=[]),
            pronunciation_tips=[],
            rhythm_feedback=ShadowingRhythmFeedback(pace_comparison="good", comment="Matches pace", tips=[]),
        ),
    )
    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, ["qwen2.5:14b"], None))
    monkeypatch.setattr("app.main.detect_tts_engine", lambda d: "macos_say")

    with TestClient(create_app(_settings(tmp_path))) as client:
        health = client.get("/api/health").json()
        assert health["tts_engine"] == "macos_say"
        assert "yt_dlp_available" in health

        res = client.post("/api/shadowing/materials/text", json={"text": "Hello team.", "title": "Greeting"})
        assert res.status_code == 202
        mat_id = res.json()["id"]

        for _ in range(30):
            mat = client.get(f"/api/shadowing/materials/{mat_id}").json()
            if mat["status"] in ("ready", "failed"):
                break
            time.sleep(0.05)
        assert mat["status"] == "ready"

        patched = client.patch(f"/api/shadowing/materials/{mat_id}/sentences/0", json={"text": "Hello team"})
        assert patched.status_code == 200
        assert patched.json()["sentences"][0]["text"] == "Hello team"

        att_res = client.post(
            f"/api/shadowing/materials/{mat_id}/attempts",
            files={"file": ("say.webm", b"0123456789abcdef", "audio/webm")},
            data={"sentence_index": "0", "feedback_language": "vi"},
        )
        assert att_res.status_code == 202
        att_id = att_res.json()["id"]

        for _ in range(30):
            att = client.get(f"/api/shadowing/attempts/{att_id}").json()
            if att["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert att["status"] == "completed"
        assert att["score_accuracy"] == 100
        assert att["score_overall"] == 91

        assert client.get(f"/api/shadowing/materials/{mat_id}/audio", headers={"Range": "bytes=0-3"}).status_code == 206
        assert client.get(f"/api/shadowing/attempts/{att_id}/audio", headers={"Range": "bytes=0-3"}).status_code == 206

        assert client.delete(f"/api/shadowing/materials/{mat_id}").status_code == 204
        assert client.get(f"/api/shadowing/attempts/{att_id}").status_code == 404


def test_shadowing_youtube_validation_and_trim_flag(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, [], None))
    monkeypatch.setattr(
        "app.worker.download_youtube_audio",
        lambda url, dest_dir, mid, start_sec=0.0, end_sec=None: (
            (dest_dir / f"{mid}.wav").write_bytes(b"RIFF") or (dest_dir / f"{mid}.wav"),
            180.0,
            True,
            "Sample Video",
        ),
    )
    monkeypatch.setattr(
        "app.worker.transcribe_audio",
        lambda wav, model: TranscriptResult(text="Hello.", words=[WordItem(index=0, word="Hello.", start=0.1, end=0.5, probability=0.9)]),
    )
    with TestClient(create_app(_settings(tmp_path))) as client:
        assert client.post("/api/shadowing/materials/youtube", json={"url": "https://example.com/bad"}).status_code == 400
        ok = client.post("/api/shadowing/materials/youtube", json={"url": "https://youtu.be/abc123"})
        assert ok.status_code == 202
        mid = ok.json()["id"]
        for _ in range(30):
            mat = client.get(f"/api/shadowing/materials/{mid}").json()
            if mat["status"] == "ready":
                break
            time.sleep(0.05)
        assert mat["was_trimmed"] is True
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_api.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app.shadowing_routes'`).

- [ ] **Step 3: Mở rộng `worker.py`, tạo `shadowing_routes.py`, và cập nhật `main.py`**
  - `worker.py`: Thêm `_ShadowingMaterialJob(material_id)` và `_ShadowingAttemptJob(attempt_id)` vào cùng `_QueueItem` / `asyncio.Queue`. Material job xử lý 3 nhánh (`youtube` → `downloading` → `transcribing`; `text` → `synthesizing` → `ready`; `audio` → `converting` → `transcribing`). Attempt job gọi `convert_to_wav_and_probe(..., min_duration_sec=0.8, max_duration_sec=360.0)` → `transcribe_audio` → `align_shadowing_words` + `compute_metrics` → `evaluate_shadowing_attempt` + `compute_shadowing_overall_score`.
  - `shadowing_routes.py`: Định nghĩa toàn bộ 13 routes `/api/shadowing/*` (nhận helper upload/media hoặc định nghĩa helper dùng chung trong `app/services/audio.py` để tránh circular import với `main.py`), kiểm tra URL YouTube và độ dài văn bản ngay tại API handler để trả `400` tức thì.
  - `main.py`: Khởi tạo `ShadowingRepository`, gọi `shadowing_repo.mark_stale_jobs_failed()` trong `lifespan`, truyền `shadowing_repo` vào `EvaluationWorker`, đăng ký `shadowing_routes`, và bổ sung `yt_dlp_available` (`shutil.which("yt-dlp") is not None or importlib.util.find_spec("yt_dlp") is not None`) + `tts_engine` vào `GET /api/health`.

- [ ] **Step 4: Chạy toàn bộ test backend xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests -v`
  - Expected: Tất cả tests (cũ + Shadowing mới) đều PASS.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/worker.py voice-evaluator/backend/app/shadowing_routes.py voice-evaluator/backend/app/main.py voice-evaluator/backend/tests/test_shadowing_api.py
    git commit -m "feat(shadowing): extend sequential worker and add shadowing REST API"
    ```

---

### Task 6: Frontend Shadowing Types, API Client, Header Nav & Library Page (`/shadowing`)

**Files:**
- Modify: `voice-evaluator/frontend/src/types/evaluation.ts:135-142`
- Modify: `voice-evaluator/frontend/src/components/Header.tsx:39-55`
- Modify: `voice-evaluator/frontend/src/index.css`
- Create: `voice-evaluator/frontend/src/types/shadowing.ts`
- Create: `voice-evaluator/frontend/src/api/shadowingClient.ts`
- Create: `voice-evaluator/frontend/src/pages/ShadowingLibraryPage.tsx`
- Test: `voice-evaluator/frontend/src/pages/ShadowingLibraryPage.test.tsx`

**Interfaces:**
- Consumes: 13 endpoints `/api/shadowing/*` từ Task 5 và `requestJson` / `parseErrorMessage` (tách hoặc dùng chung fetch pattern từ `api/client.ts`).
- Produces: `src/types/shadowing.ts`, `src/api/shadowingClient.ts`, `ShadowingLibraryPage`.

- [ ] **Step 1: Tạo `src/types/shadowing.ts`, `src/api/shadowingClient.ts` và cập nhật `evaluation.ts`, `Header.tsx`**
  - `evaluation.ts`: thêm `yt_dlp_available?: boolean` và `tts_engine?: 'kokoro' | 'macos_say' | 'none'` vào `HealthResponse`.
  - `Header.tsx`: thêm `<NavLink to="/shadowing">Shadowing</NavLink>` giữa `Đánh giá mới` và `Lịch sử`.
  - `shadowing.ts` & `shadowingClient.ts`: khớp 1-1 với JSON schema backend (`createYouTubeMaterial`, `createTextMaterial`, `createAudioMaterial`, `listMaterials`, `getMaterial`, `updateSentence`, `deleteMaterial`, `getMaterialAudioUrl`, `createAttempt`, `listAttempts`, `getAttempt`, `deleteAttempt`, `getAttemptAudioUrl`).

- [ ] **Step 2: Viết failing tests trong `voice-evaluator/frontend/src/pages/ShadowingLibraryPage.test.tsx`**

```tsx
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { ShadowingLibraryPage } from './ShadowingLibraryPage';
import * as sClient from '../api/shadowingClient';

describe('ShadowingLibraryPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('switches 3 input tabs, validates >600 words, creates text material and deletes item', async () => {
    vi.spyOn(sClient, 'listMaterials').mockResolvedValue([
      {
        id: 'm1',
        title: 'Standup Clip',
        source_type: 'youtube',
        duration_sec: 45,
        ref_wpm: 124,
        sentence_count: 4,
        attempt_count: 2,
        best_score: 84,
        status: 'ready',
        created_at: '2026-12-06T10:00:00Z',
      },
    ]);
    const createTextSpy = vi.spyOn(sClient, 'createTextMaterial').mockResolvedValue({
      id: 'm2',
      status: 'queued',
    } as any);
    vi.spyOn(sClient, 'getMaterial').mockResolvedValue({ id: 'm2', status: 'ready' } as any);
    const delSpy = vi.spyOn(sClient, 'deleteMaterial').mockResolvedValue(undefined);

    const user = userEvent.setup();
    render(<MemoryRouter><ShadowingLibraryPage /></MemoryRouter>);

    expect(await screen.findByText('Standup Clip')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Đoạn văn tiếng Anh/i }));

    const textarea = screen.getByPlaceholderText(/Dán đoạn văn/i);
    await user.type(textarea, 'word '.repeat(601));
    await user.click(screen.getByRole('button', { name: /Tạo bài mẫu Shadowing/i }));
    expect(await screen.findByText(/600 từ/i)).toBeInTheDocument();

    await user.clear(textarea);
    await user.type(textarea, 'Hello team, let us review the sprint.');
    await user.click(screen.getByRole('button', { name: /Tạo bài mẫu Shadowing/i }));
    await waitFor(() => expect(createTextSpy).toHaveBeenCalled());

    await user.click(screen.getByRole('button', { name: /Xóa/i }));
    expect(delSpy).toHaveBeenCalledWith('m1');
  });
});
```

- [ ] **Step 3: Chạy test để xác nhận FAIL**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/ShadowingLibraryPage.test.tsx`
  - Expected: FAIL.

- [ ] **Step 4: Implement `ShadowingLibraryPage.tsx` và bổ sung CSS trong `index.css`**
  - 3 tab nguồn bài mẫu (`Link YouTube` với URL + `start_sec`/`end_sec` + tiêu đề; `Đoạn văn tiếng Anh` với textarea đếm từ `<= 600` + chọn giọng US/UK Kokoro; `Tải file Audio` với `<input type="file">`).
  - Poll `getMaterial(id)` mỗi `1200ms` khi tạo bài mẫu mới, tự chuyển sang `/shadowing/${id}` khi `ready` (hoặc báo `error_message` nếu `failed`).
  - Danh sách thư viện bài mẫu hiển thị loại nguồn, thời lượng, số câu, điểm cao nhất, nút `Luyện ngay` và `Xóa`.

- [ ] **Step 5: Chạy test xác nhận PASS và Commit**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/ShadowingLibraryPage.test.tsx`
  - Expected: `1 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/frontend/src/types/evaluation.ts voice-evaluator/frontend/src/types/shadowing.ts voice-evaluator/frontend/src/api/shadowingClient.ts voice-evaluator/frontend/src/components/Header.tsx voice-evaluator/frontend/src/pages/ShadowingLibraryPage.tsx voice-evaluator/frontend/src/pages/ShadowingLibraryPage.test.tsx voice-evaluator/frontend/src/index.css
    git commit -m "feat(frontend): add Shadowing header tab, client and library page"
    ```

---

### Task 7: Frontend Shadowing Practice Room (`/shadowing/:id`), Routing & Full Verification

**Files:**
- Create: `voice-evaluator/frontend/src/components/ShadowingPlayer.tsx`
- Create: `voice-evaluator/frontend/src/components/ShadowingResultPanel.tsx`
- Create: `voice-evaluator/frontend/src/pages/ShadowingPracticePage.tsx`
- Modify: `voice-evaluator/frontend/src/components/AudioRecorder.tsx:3-9` (thêm prop tùy chọn `maxDurationSec?: number`, `warnDurationSec?: number` giữ mặc định 15p/5p)
- Modify: `voice-evaluator/frontend/src/App.tsx:41-46`
- Test: `voice-evaluator/frontend/src/pages/ShadowingPracticePage.test.tsx`

**Interfaces:**
- Consumes: `ShadowingMaterialRecord`, `ShadowingAttemptRecord`, `shadowingClient` (Task 6), `AudioRecorder` (`components/AudioRecorder.tsx`), `getHealth` (`api/client.ts`).
- Produces: `ShadowingPlayer`, `ShadowingResultPanel`, `ShadowingPracticePage`, routes `/shadowing` & `/shadowing/:id`.

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/frontend/src/pages/ShadowingPracticePage.test.tsx`**

```tsx
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { ShadowingPracticePage } from './ShadowingPracticePage';
import * as sClient from '../api/shadowingClient';
import * as mainClient from '../api/client';

const mockMaterial: any = {
  id: 'm1',
  title: 'Tech Lead Tips',
  source_type: 'youtube',
  source_url: 'https://youtu.be/abc123',
  duration_sec: 12.0,
  ref_wpm: 128,
  was_trimmed: true,
  status: 'ready',
  full_text: 'Latency spiked right after rollout. Check the logs.',
  sentences: [
    { index: 0, text: 'Latency spiked right after rollout.', start: 0.0, end: 3.5, words: [] },
    { index: 1, text: 'Check the logs.', start: 3.6, end: 5.5, words: [] },
  ],
  created_at: '2026-12-06T10:00:00Z',
};

const mockAttempt: any = {
  id: 'att-1',
  material_id: 'm1',
  sentence_index: 0,
  reference_text: 'Latency spiked right after rollout.',
  ref_duration_sec: 3.5,
  ref_wpm: 128,
  duration_sec: 3.8,
  status: 'completed',
  feedback_language: 'vi',
  llm_model: 'qwen2.5:14b',
  spoken_text: 'Latency spike right after rollout',
  word_diff: [
    { ref_word: 'Latency', spoken_word: 'Latency', status: 'correct', confidence: 0.95 },
    { ref_word: 'spiked', spoken_word: 'spike', status: 'substituted', start: 0.8, end: 1.3, confidence: 0.52 },
  ],
  metrics: { wpm: 118, pause_count: 0, long_pauses: [], speech_ratio: 0.9, filler_words: {}, avg_word_confidence: 0.8, low_confidence_words: [] },
  feedback: {
    pronunciation_score: 80,
    rhythm_fluency_score: 82,
    summary: { overall_comment: 'Khá sát mẫu', strengths: ['Ngắt nghỉ ổn'], improvements: ['Âm cuối'] },
    pronunciation_tips: [{ word: 'spiked', ipa: '/spaɪkt/', issue_type: 'mispronounced', tip: 'Bật âm /kt/' }],
    rhythm_feedback: { pace_comparison: 'good', comment: 'Gần bằng tốc độ mẫu', tips: ['Nối right after'] },
  },
  score_overall: 83,
  score_accuracy: 86,
  score_pronunciation: 80,
  score_rhythm_fluency: 82,
  created_at: '2026-12-06T10:05:00Z',
};

describe('ShadowingPracticePage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(sClient, 'getMaterial').mockResolvedValue(mockMaterial);
    vi.spyOn(sClient, 'listAttempts').mockResolvedValue([mockAttempt]);
    vi.spyOn(sClient, 'getAttempt').mockResolvedValue(mockAttempt);
    vi.spyOn(mainClient, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: true,
      ollama_models: ['qwen2.5:14b'],
      default_llm_model: 'qwen2.5:14b',
      error: null,
    });
  });

  it('supports sentence/full mode, blind mode, speed control, inline edit, and word-diff comparison', async () => {
    const patchSpy = vi.spyOn(sClient, 'updateSentence').mockResolvedValue({
      ...mockMaterial,
      sentences: [
        { ...mockMaterial.sentences[0], text: 'Latency spiked after rollout.' },
        mockMaterial.sentences[1],
      ],
    });
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/shadowing/m1']}>
        <Routes>
          <Route path="/shadowing/:id" element={<ShadowingPracticePage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('Tech Lead Tips')).toBeInTheDocument();
    expect(screen.getByText(/83/)).toBeInTheDocument();
    expect(screen.getByText(/118 WPM/i)).toBeInTheDocument();
    expect(screen.getByText(/\/spaɪkt\//)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Nghe giọng mẫu/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Nghe giọng của bạn/i })).toBeInTheDocument();

    const refAudio = screen.getByTestId('shadowing-ref-audio') as HTMLAudioElement;
    await user.click(screen.getByRole('button', { name: '0.85x' }));
    expect(refAudio.playbackRate).toBeCloseTo(0.85, 2);

    await user.click(screen.getByRole('checkbox', { name: /Ẩn chữ/i }));
    expect(screen.getByTestId('sentence-list')).toHaveClass('blind-mode');

    await user.click(screen.getByRole('button', { name: /Sửa câu #1/i }));
    const editInput = screen.getByDisplayValue('Latency spiked right after rollout.');
    await user.clear(editInput);
    await user.type(editInput, 'Latency spiked after rollout.');
    await user.click(screen.getByRole('button', { name: /Lưu câu/i }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith('m1', 0, 'Latency spiked after rollout.'));
  });
});
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/ShadowingPracticePage.test.tsx`
  - Expected: FAIL.

- [ ] **Step 3: Implement `ShadowingPlayer.tsx`, `ShadowingResultPanel.tsx`, `ShadowingPracticePage.tsx`, và cập nhật `App.tsx`**
  - `ShadowingPlayer.tsx`: Điều khiển `<audio data-testid="shadowing-ref-audio">` cho câu đang chọn `[sentence.start, sentence.end]` hoặc cả bài, tốc độ (`0.75x`, `0.85x`, `1.0x`, `1.15x`, `1.25x`), Loop câu, Prev/Next câu, Blind mode (`class="blind-mode"` làm mờ chữ câu mẫu, hover/tắt để hiện), và nút `Sửa câu #N` / `Lưu câu` gọi `updateSentence`.
  - `ShadowingResultPanel.tsx`: Điểm tổng + 3 điểm thành phần (`Độ chính xác`, `Phát âm`, `Nhịp điệu`), so sánh `WPM`, dải Word Diff tô màu (`correct`, `substituted`, `missed`, `extra`, `low-conf`), nút `[▶ Nghe giọng mẫu]` & `[▶ Nghe giọng của bạn]`, mẹo phát âm (IPA + tip) và nhận xét nhịp điệu.
  - `ShadowingPracticePage.tsx`: Tải material + danh sách attempts, chuyển chế độ `Luyện từng câu` / `Luyện cả bài`, tích hợp `AudioRecorder` (tối đa 6 phút, gửi `createAttempt` + poll tới khi `completed`), và hiển thị lịch sử các lần nhại của bài mẫu.
  - `App.tsx`: Thêm `<Route path="/shadowing" element={<ShadowingLibraryPage />} />` và `<Route path="/shadowing/:id" element={<ShadowingPracticePage />} />`.

- [ ] **Step 4: Chạy toàn bộ test suite Backend + Frontend + Production Build và Commit**
  - Run backend tests: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests -v` → Expected: toàn bộ test cũ (25) + Shadowing mới PASS.
  - Run frontend tests: `cd voice-evaluator/frontend && npm test -- --run` → Expected: toàn bộ test cũ (4) + Shadowing mới PASS.
  - Run frontend build: `cd voice-evaluator/frontend && npm run build` → Expected: 0 errors.
  - Commit:
    ```bash
    git add voice-evaluator/frontend/src/components/ShadowingPlayer.tsx voice-evaluator/frontend/src/components/ShadowingResultPanel.tsx voice-evaluator/frontend/src/pages/ShadowingPracticePage.tsx voice-evaluator/frontend/src/pages/ShadowingPracticePage.test.tsx voice-evaluator/frontend/src/App.tsx
    git commit -m "feat(frontend): add ShadowingPracticePage, player, word-diff panel and routing"
    ```
