# Local Voice Evaluator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Xây dựng ứng dụng web chạy 100% cục bộ giúp người dùng thu âm hoặc tải file ghi âm tiếng Anh lên, nhận diện giọng nói bằng `mlx-whisper`, chấm điểm thang 0–100 kèm sửa lỗi thực chiến qua `Ollama`, đồng bộ audio-transcript tương tác và lưu lịch sử tiến bộ vào SQLite.

**Architecture:** Kiến trúc tách 2 lớp gồm Backend (`FastAPI` + `SQLite` + `asyncio.Queue` xử lý tuần tự) và Frontend (`React` + `Vite` + `TypeScript` dùng `vite` proxy `/api` về `127.0.0.1:8000`). Pipeline xử lý âm thanh chạy qua 3 bước cố định (`ffmpeg` chuẩn hóa `16kHz mono PCM WAV` → `mlx-whisper` trích xuất transcript + timestamp/confidence từng từ + chỉ số trôi chảy xác định → `Ollama` xuất JSON schema chấm điểm & sửa lỗi), lưu trữ toàn bộ audio và DB trong `voice-evaluator/data/`.

**Tech Stack:** Python 3.12 (`FastAPI`, `uvicorn`, `pydantic`, `httpx`, `mlx-whisper`, `pytest`), `ffmpeg`/`ffprobe`, `Ollama` (`qwen2.5:14b`), `SQLite`, React 18 + Vite + TypeScript + `react-router-dom` + `vitest` + `@testing-library/react`.

**Spec:** `docs/superpowers/specs/2026-12-03-voice-evaluator-design.md`

---

## Global Constraints

- **Nền tảng & AI 100% Local:** Chạy trên macOS Apple Silicon (`arm64`, 32 GB RAM); không gọi bất kỳ cloud API nào khi xử lý hay chấm điểm.
- **Toolchain & Setup:** Yêu cầu Python `>= 3.10` (`python@3.12` qua Homebrew), `node v24.22.0`, `ffmpeg`/`ffprobe`, và `ollama` qua `./setup.sh`.
- **Cô lập Repository:** Toàn bộ mã nguồn đặt trong `voice-evaluator/`; không chỉnh sửa `sessions/`; đưa `voice-evaluator/data/`, `voice-evaluator/backend/.venv/`, `voice-evaluator/frontend/node_modules/`, và `voice-evaluator/frontend/dist/` vào `.gitignore`.
- **Giới hạn Audio:** Chỉ chấp nhận đuôi `.mp3`, `.wav`, `.m4a`, `.webm`, `.ogg`; dung lượng tối đa `50 MB`; thời lượng hợp lệ `2.0 <= duration_sec <= 900.0` giây (15 phút), hiển thị cảnh báo nhẹ trên UI khi `> 5 phút` (`300 giây`).
- **Model AI Mặc định:** STT dùng `mlx-whisper` với `mlx-community/whisper-large-v3-turbo` (`language="en"`, `word_timestamps=True`); LLM dùng Ollama `qwen2.5:14b` (`stream: false`, `options: {"temperature": 0.2, "num_ctx": 8192}`, ép JSON Schema qua `format`).
- **Công thức Điểm Tổng:** Backend kẹp 4 điểm thành phần về số nguyên `[0, 100]` và tính `score_overall = round(0.25 * pronunciation + 0.30 * grammar + 0.20 * vocabulary + 0.25 * fluency)`.
- **Xử lý Tuần tự & Ngôn ngữ:** Background worker chạy qua `asyncio.Queue` tuần tự 1 job mỗi lượt; ngôn ngữ giải thích mặc định `"vi"` (giải thích tiếng Việt + trích dẫn tiếng Anh), cho phép chuyển `"en"`.

## Review Focus

1. **Audio im lặng, nhiễu không có tiếng Anh, hoặc thời lượng `< 2.0s` / `> 900.0s`:** Backend phải chuyển job sang `failed` kèm `error_message` rõ ràng, tuyệt đối không gửi transcript rỗng sang Ollama *(tested in Task 2 & Task 3)*.
2. **Ollama chưa bật (`localhost:11434`), chưa pull model, hoặc trả JSON hỏng:** `/api/health` phải phản ánh đúng trạng thái offline; worker chỉ retry JSON hỏng tối đa `1` lần trước khi chuyển job sang `failed` với thông báo nhắc bật Ollama mà không làm chết vòng lặp worker *(tested in Task 4 & Task 5)*.
3. **LLM bịa từ phát âm yếu hoặc bịa timestamp không có thật:** Backend phải lọc bỏ mọi `pronunciation_issues` không nằm trong `low_confidence_words` của Whisper và ghim đúng `timestamp`/`confidence` từ Whisper *(tested in Task 3)*.
4. **Server khởi động lại khi còn job dang dở trong SQLite (`queued`/`converting`/`transcribing`/`evaluating`):** Startup hook phải tự chuyển các job kẹt sang `failed` để UI không poll vô hạn *(tested in Task 1)*.
5. **Audio thu từ trình duyệt (`.webm`) hoặc upload (`.m4a`/`.mp3`) cần tua chính xác khi click từ trên transcript:** `ffmpeg` chuẩn hóa sang `16kHz mono PCM WAV` cho Whisper trong khi `GET /api/evaluations/{id}/audio` phục vụ file gốc hỗ trợ HTTP `Range` (`206 Partial Content`) *(tested in Task 2 & Task 5)*.

---

## File Structure

- `.gitignore` — Bỏ qua dữ liệu audio, SQLite DB, virtualenv Python, `node_modules`, và build output.
- `voice-evaluator/setup.sh` — Script cài đặt một lần (`python@3.12`, `ffmpeg`, `ollama`, tạo venv, cài pip/npm packages, hướng dẫn/kiểm tra pull model).
- `voice-evaluator/start.sh` — Script một lệnh khởi chạy FastAPI backend (`:8000`) và Vite frontend (`:5173`), kiểm tra Ollama.
- `voice-evaluator/backend/requirements.txt` — Danh sách thư viện Python (`fastapi`, `uvicorn`, `python-multipart`, `pydantic`, `pydantic-settings`, `httpx`, `mlx-whisper`, `pytest`).
- `voice-evaluator/backend/app/__init__.py` — Package marker cho backend.
- `voice-evaluator/backend/app/config.py` — Cấu hình `Settings` (đường dẫn `data_dir`, `db_path`, `audio_dir`, `whisper_model`, `default_llm_model`, `ollama_base_url`).
- `voice-evaluator/backend/app/models.py` — Các Pydantic schema & Enum dùng chung giữa DB, services, worker và API.
- `voice-evaluator/backend/app/db.py` — `EvaluationRepository` thao tác bảng `evaluations` trên SQLite.
- `voice-evaluator/backend/app/services/__init__.py` — Package marker cho services.
- `voice-evaluator/backend/app/services/audio.py` — Kiểm tra định dạng/dung lượng upload và chạy `ffmpeg`/`ffprobe` chuẩn hóa WAV.
- `voice-evaluator/backend/app/services/metrics.py` — Bộ tính chỉ số âm học & trôi chảy xác định (`wpm`, `long_pauses`, `speech_ratio`, `filler_words`, `low_confidence_words`).
- `voice-evaluator/backend/app/services/whisper_service.py` — Wrapper gọi `mlx_whisper.transcribe` và chuẩn hóa `TranscriptResult`.
- `voice-evaluator/backend/app/services/matcher.py` — Khớp timestamp cho lỗi ngữ pháp/diễn đạt và lọc/ghim `pronunciation_issues` theo Whisper.
- `voice-evaluator/backend/app/services/ollama_service.py` — Kiểm tra health Ollama, gọi `/api/chat` với JSON Schema, retry 1 lần, và tính `overall` score.
- `voice-evaluator/backend/app/worker.py` — `EvaluationWorker` dùng `asyncio.Queue` điều phối pipeline 3 bước hoặc bước re-evaluate tuần tự.
- `voice-evaluator/backend/app/main.py` — FastAPI app factory `create_app`, lifespan hooks, và toàn bộ REST endpoints `/api/*`.
- `voice-evaluator/backend/tests/test_db.py` — Unit tests cho `EvaluationRepository` và khôi phục job kẹt khi khởi động.
- `voice-evaluator/backend/tests/test_audio_and_metrics.py` — Unit tests cho validation/ffmpeg và tính chỉ số `metrics`.
- `voice-evaluator/backend/tests/test_whisper_and_matcher.py` — Unit tests cho `whisper_service` và chống bịa lỗi/khớp timestamp.
- `voice-evaluator/backend/tests/test_ollama_service.py` — Unit tests cho scoring, JSON schema retry, và lỗi kết nối Ollama.
- `voice-evaluator/backend/tests/test_api.py` — Integration tests cho toàn bộ API & worker (mock ffmpeg/whisper/ollama).
- `voice-evaluator/frontend/package.json` — Cấu hình dependencies (`react`, `react-router-dom`) và test/build (`vite`, `vitest`, `@testing-library/react`).
- `voice-evaluator/frontend/vite.config.ts` — Cấu hình proxy `/api` về `http://127.0.0.1:8000` và môi trường test `jsdom`.
- `voice-evaluator/frontend/index.html` — Entry HTML cho Vite app.
- `voice-evaluator/frontend/src/types/evaluation.ts` — TypeScript interfaces khớp 1-1 với JSON backend.
- `voice-evaluator/frontend/src/api/client.ts` — HTTP client gọi `/api/*` và helper tạo URL audio.
- `voice-evaluator/frontend/src/components/Header.tsx` — Thanh điều hướng (Đánh giá mới, Lịch sử) kèm badge trạng thái AI local.
- `voice-evaluator/frontend/src/components/AudioRecorder.tsx` — Thu âm `MediaRecorder` + sóng âm Canvas/WebAudio + giới hạn 15 phút + nghe thử.
- `voice-evaluator/frontend/src/components/AudioUploader.tsx` — Kéo-thả/chọn file audio, kiểm tra `<= 50 MB` và cảnh báo `> 5 phút`.
- `voice-evaluator/frontend/src/pages/HomePage.tsx` — Màn hình Đánh giá mới + theo dõi tiến trình 3 bước qua polling.
- `voice-evaluator/frontend/src/components/ScoreSummary.tsx` — Vòng điểm tổng 0–100, 4 thanh thành phần, dải chỉ số nhanh và tóm tắt.
- `voice-evaluator/frontend/src/components/InteractiveTranscript.tsx` — Transcript đồng bộ audio hiện hành, highlight từ phát âm yếu & cụm sai ngữ pháp.
- `voice-evaluator/frontend/src/components/FeedbackTabs.tsx` — 4 tab sửa lỗi chi tiết (Ngữ pháp, Phát âm, Diễn đạt tự nhiên, Từ vựng) kèm nút nhảy giây.
- `voice-evaluator/frontend/src/pages/ResultPage.tsx` — Màn hình Báo cáo kết quả tích hợp trình phát audio và nút Chấm lại.
- `voice-evaluator/frontend/src/components/ProgressChart.tsx` — Biểu đồ đường SVG hiển thị xu hướng điểm tổng & 4 thành phần theo thời gian.
- `voice-evaluator/frontend/src/pages/HistoryPage.tsx` — Màn hình Lịch sử & Tiến bộ với tìm kiếm, xem lại và xóa bài.
- `voice-evaluator/frontend/src/App.tsx` & `voice-evaluator/frontend/src/main.tsx` — Định tuyến React Router (`/`, `/evaluations/:id`, `/history`).
- `voice-evaluator/frontend/src/index.css` — Style gọn gàng, sạch sẽ cho toàn bộ ứng dụng.
- `voice-evaluator/frontend/src/pages/HomePage.test.tsx`, `ResultPage.test.tsx`, `HistoryPage.test.tsx` — Component/page tests với Vitest & Testing Library.

---

### Task 1: Project Skeleton, Setup/Start Scripts, Config, Models & SQLite Repository

**Files:**
- Create: `.gitignore`
- Create: `voice-evaluator/setup.sh`
- Create: `voice-evaluator/start.sh`
- Create: `voice-evaluator/backend/requirements.txt`
- Create: `voice-evaluator/backend/app/__init__.py`
- Create: `voice-evaluator/backend/app/config.py`
- Create: `voice-evaluator/backend/app/models.py`
- Create: `voice-evaluator/backend/app/db.py`
- Test: `voice-evaluator/backend/tests/test_db.py`

**Interfaces:**
- Consumes: Không phụ thuộc task trước.
- Produces:
  - `Settings` (`data_dir`, `audio_dir`, `db_path`, `whisper_model="mlx-community/whisper-large-v3-turbo"`, `default_llm_model="qwen2.5:14b"`, `ollama_base_url="http://localhost:11434"`)
  - `EvaluationStatus`, `FeedbackLanguage`, `WordItem`, `LongPause`, `LowConfidenceWord`, `AcousticMetrics`, `ScoreBreakdown`, `EvaluationSummary`, `GrammarIssue`, `PronunciationIssue`, `NaturalPhrasing`, `VocabularyNote`, `EvaluationFeedback`, `EvaluationRecord`, `EvaluationListItem`, `HealthResponse`
  - `EvaluationRepository(db_path: Path)` với `init_db()`, `create(...)`, `get(eval_id)`, `list_all(q=None)`, `update_status(eval_id, status, error_message=None)`, `save_transcription(eval_id, duration_sec, transcript_text, words, metrics)`, `save_evaluation(eval_id, feedback, score_overall, feedback_language=None, llm_model=None)`, `mark_stale_jobs_failed() -> int`, `delete(eval_id) -> EvaluationRecord | None`

- [ ] **Step 1: Tạo `.gitignore`, `requirements.txt`, `setup.sh`, `start.sh` và khung thư mục `voice-evaluator/`**
  - `.gitignore` bỏ qua `voice-evaluator/data/`, `voice-evaluator/backend/.venv/`, `voice-evaluator/frontend/node_modules/`, `voice-evaluator/frontend/dist/`, `__pycache__/`, `.pytest_cache/`, `.DS_Store`.
  - `voice-evaluator/backend/requirements.txt` liệt kê: `fastapi>=0.115.0`, `uvicorn[standard]>=0.32.0`, `python-multipart>=0.0.12`, `pydantic>=2.9.0`, `pydantic-settings>=2.6.0`, `httpx>=0.27.0`, `mlx-whisper>=0.4.0`, `pytest>=8.3.0`.
  - `voice-evaluator/setup.sh` (executable): kiểm tra/cài `python@3.12`, `ffmpeg`, `ollama` qua `brew` nếu thiếu; tạo `backend/.venv` bằng `python3.12 -m venv`; `pip install -r backend/requirements.txt`; `npm install` trong `frontend/`; kiểm tra và pull model `qwen2.5:14b` nếu Ollama đang chạy (hoặc in hướng dẫn chạy `ollama serve && ollama pull qwen2.5:14b`).
  - `voice-evaluator/start.sh` (executable): kiểm tra `http://localhost:11434/api/tags` (cảnh báo nếu Ollama chưa bật), chạy `backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000` nền và `npm run dev` trong `frontend/`, trap `SIGINT`/`SIGTERM` để tắt gọn cả 2 process.
  - Chuẩn bị môi trường test backend ngay sau khi tạo khung: cài `python@3.12` (nếu chưa có), tạo `voice-evaluator/backend/.venv`, và cài các gói test/backend (`fastapi`, `pydantic`, `pydantic-settings`, `httpx`, `pytest`, `python-multipart`).

- [ ] **Step 2: Viết các failing tests trong `voice-evaluator/backend/tests/test_db.py`**

```python
from pathlib import Path
from app.db import EvaluationRepository
from app.models import (
    AcousticMetrics,
    EvaluationFeedback,
    EvaluationStatus,
    FeedbackLanguage,
    ScoreBreakdown,
    EvaluationSummary,
    WordItem,
)

def test_crud_and_search(tmp_path: Path):
    repo = EvaluationRepository(tmp_path / "app.db")
    repo.init_db()
    created = repo.create(
        eval_id="eval-1",
        title="Monday Standup",
        audio_filename="standup.m4a",
        audio_path=str(tmp_path / "standup.m4a"),
        feedback_language=FeedbackLanguage.vi,
        whisper_model="mlx-community/whisper-large-v3-turbo",
        llm_model="qwen2.5:14b",
    )
    assert created.status == EvaluationStatus.queued
    assert repo.get("eval-1") is not None

    words = [WordItem(index=0, word="Hello", start=0.1, end=0.5, probability=0.95)]
    metrics = AcousticMetrics(
        wpm=120.0,
        pause_count=0,
        long_pauses=[],
        speech_ratio=0.8,
        filler_words={},
        avg_word_confidence=0.95,
        low_confidence_words=[],
    )
    repo.save_transcription("eval-1", 12.5, "Hello team today", words, metrics)

    feedback = EvaluationFeedback(
        scores=ScoreBreakdown(pronunciation=74, grammar=76, vocabulary=80, fluency=75),
        summary=EvaluationSummary(overall_comment="Good", strengths=["Clear"], improvements=["Pacing"]),
        grammar_issues=[],
        pronunciation_issues=[],
        natural_phrasings=[],
        vocabulary_notes=[],
    )
    repo.save_evaluation("eval-1", feedback, score_overall=76)

    fetched = repo.get("eval-1")
    assert fetched is not None
    assert fetched.status == EvaluationStatus.completed
    assert fetched.score_overall == 76
    assert len(repo.list_all(q="Standup")) == 1
    assert len(repo.list_all(q="team today")) == 1
    assert len(repo.list_all(q="nonexistent")) == 0

    deleted = repo.delete("eval-1")
    assert deleted is not None and deleted.id == "eval-1"
    assert repo.get("eval-1") is None


def test_mark_stale_jobs_failed_on_startup(tmp_path: Path):
    repo = EvaluationRepository(tmp_path / "app.db")
    repo.init_db()
    for eid, status in [
        ("q1", EvaluationStatus.queued),
        ("c1", EvaluationStatus.converting),
        ("t1", EvaluationStatus.transcribing),
        ("e1", EvaluationStatus.evaluating),
        ("done", EvaluationStatus.completed),
        ("err", EvaluationStatus.failed),
    ]:
        repo.create(
            eval_id=eid,
            title=eid,
            audio_filename=f"{eid}.wav",
            audio_path=str(tmp_path / f"{eid}.wav"),
            feedback_language=FeedbackLanguage.vi,
            whisper_model="m",
            llm_model="qwen2.5:14b",
        )
        repo.update_status(eid, status, error_message="old err" if status == EvaluationStatus.failed else None)

    changed = repo.mark_stale_jobs_failed()
    assert changed == 4
    for eid in ("q1", "c1", "t1", "e1"):
        rec = repo.get(eid)
        assert rec is not None and rec.status == EvaluationStatus.failed
        assert rec.error_message is not None and len(rec.error_message) > 0
    assert repo.get("done").status == EvaluationStatus.completed
    assert repo.get("err").error_message == "old err"
```

- [ ] **Step 3: Chạy test để xác nhận FAIL trước khi viết code**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_db.py -v`
  - Expected: FAIL với `ModuleNotFoundError: No module named 'app'`.

- [ ] **Step 4: Implement `config.py`, `models.py` và `db.py`**
  - `voice-evaluator/backend/app/config.py`: `Settings(BaseSettings)` chứa `data_dir`, `audio_dir`, `db_path`, `whisper_model: str = "mlx-community/whisper-large-v3-turbo"`, `default_llm_model: str = "qwen2.5:14b"`, `ollama_base_url: str = "http://localhost:11434"`, `ensure_dirs()`.
  - `voice-evaluator/backend/app/models.py`: Định nghĩa các Enum và Pydantic `BaseModel` đúng các trường trong Interfaces (`WordItem` có `index`, `word`, `start`, `end`, `probability`; `GrammarIssue` có `original`, `corrected`, `explanation`, `severity`, `start_time: float | None = None`, `end_time: float | None = None`; `PronunciationIssue` có `word`, `timestamp`, `confidence`, `ipa`, `tip`; `NaturalPhrasing` có `original`, `improved`, `reason`, `start_time: float | None = None`, `end_time: float | None = None`; `VocabularyNote` có `phrase`, `type`, `suggestion`, `explanation`; `EvaluationRecord` phản ánh đủ mọi cột của bảng `evaluations`).
  - `voice-evaluator/backend/app/db.py`: `EvaluationRepository` dùng `sqlite3` (với `row_factory = sqlite3.Row`), tạo bảng `evaluations` đúng schema trong Spec mục 5.3, serialize/deserialize `words_json`, `metrics_json`, `evaluation_json`, sắp xếp `list_all` theo `created_at DESC`, `mark_stale_jobs_failed` cập nhật mọi dòng có `status IN ('queued','converting','transcribing','evaluating')` sang `'failed'`.

- [ ] **Step 5: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_db.py -v`
  - Expected: `2 passed`.
  - Commit:
    ```bash
    git add .gitignore voice-evaluator/setup.sh voice-evaluator/start.sh voice-evaluator/backend/requirements.txt voice-evaluator/backend/app/__init__.py voice-evaluator/backend/app/config.py voice-evaluator/backend/app/models.py voice-evaluator/backend/app/db.py voice-evaluator/backend/tests/test_db.py
    git commit -m "feat(backend): add skeleton, config, models and SQLite repository"
    ```

---

### Task 2: Audio Normalization (`ffmpeg`) & Deterministic Acoustic/Fluency Metrics

**Files:**
- Create: `voice-evaluator/backend/app/services/__init__.py`
- Create: `voice-evaluator/backend/app/services/audio.py`
- Create: `voice-evaluator/backend/app/services/metrics.py`
- Test: `voice-evaluator/backend/tests/test_audio_and_metrics.py`

**Interfaces:**
- Consumes: `WordItem`, `LongPause`, `LowConfidenceWord`, `AcousticMetrics` từ `app.models` (Task 1).
- Produces:
  - `ALLOWED_EXTENSIONS = {".mp3", ".wav", ".m4a", ".webm", ".ogg"}`
  - `MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024`
  - `MIN_DURATION_SEC = 2.0`, `MAX_DURATION_SEC = 900.0`
  - `AudioValidationError(Exception)`
  - `validate_upload_metadata(filename: str, size_bytes: int) -> str` (trả về extension chữ thường)
  - `convert_to_wav_and_probe(input_path: Path, output_wav_path: Path) -> float`
  - `compute_metrics(words: list[WordItem], duration_sec: float) -> AcousticMetrics`

- [ ] **Step 1: Viết các failing tests trong `voice-evaluator/backend/tests/test_audio_and_metrics.py`**

```python
from pathlib import Path
from unittest.mock import MagicMock
import pytest
from app.models import WordItem
from app.services.audio import (
    AudioValidationError,
    MAX_FILE_SIZE_BYTES,
    convert_to_wav_and_probe,
    validate_upload_metadata,
)
from app.services.metrics import compute_metrics


def test_validate_upload_metadata():
    assert validate_upload_metadata("voice.M4A", 1024) == ".m4a"
    with pytest.raises(AudioValidationError):
        validate_upload_metadata("notes.txt", 100)
    with pytest.raises(AudioValidationError):
        validate_upload_metadata("big.mp3", MAX_FILE_SIZE_BYTES + 1)


def test_convert_to_wav_and_probe_duration_bounds(monkeypatch, tmp_path: Path):
    def fake_run(cmd, capture_output, text, check):
        res = MagicMock(returncode=0, stdout="1.5\n", stderr="")
        return res

    monkeypatch.setattr("app.services.audio.subprocess.run", fake_run)
    with pytest.raises(AudioValidationError, match="2 giây"):
        convert_to_wav_and_probe(tmp_path / "in.webm", tmp_path / "out.wav")

    def fake_run_too_long(cmd, capture_output, text, check):
        return MagicMock(returncode=0, stdout="905.0\n", stderr="")

    monkeypatch.setattr("app.services.audio.subprocess.run", fake_run_too_long)
    with pytest.raises(AudioValidationError, match="15 phút"):
        convert_to_wav_and_probe(tmp_path / "in.webm", tmp_path / "out.wav")


def test_compute_metrics_wpm_pauses_fillers_and_low_confidence():
    words = [
        WordItem(index=0, word="Um,", start=0.5, end=0.8, probability=0.90),
        WordItem(index=1, word="I", start=0.9, end=1.0, probability=0.45),
        WordItem(index=2, word="went", start=1.1, end=1.4, probability=0.92),
        WordItem(index=3, word="you", start=2.7, end=2.9, probability=0.88),
        WordItem(index=4, word="know,", start=2.95, end=3.2, probability=0.85),
        WordItem(index=5, word="yesterday.", start=3.3, end=3.9, probability=0.42),
    ]
    metrics = compute_metrics(words, duration_sec=6.0)
    assert metrics.wpm == pytest.approx(60.0, abs=0.5)
    assert metrics.pause_count == 1
    assert len(metrics.long_pauses) == 1
    assert metrics.long_pauses[0].duration == pytest.approx(1.3, abs=0.05)
    assert metrics.filler_words.get("um") == 1
    assert metrics.filler_words.get("you know") == 1
    # "I" (single letter with prob 0.45 >= 0.35) is skipped; "yesterday." (0.42 < 0.65) is kept
    assert [w.word for w in metrics.low_confidence_words] == ["yesterday"]
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_audio_and_metrics.py -v`
  - Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Implement `audio.py` và `metrics.py`**
  - `audio.py`:
    - `validate_upload_metadata`: kiểm tra suffix trong `ALLOWED_EXTENSIONS`, `0 < size_bytes <= MAX_FILE_SIZE_BYTES`, ném `AudioValidationError` với thông báo tiếng Việt rõ ràng.
    - `convert_to_wav_and_probe`: gọi `ffmpeg -y -i <in> -ac 1 -ar 16000 -c:a pcm_s16le <out>`, sau đó gọi `ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 <out>`. Nếu subprocess lỗi, ném `AudioValidationError`. Kiểm tra `2.0 <= duration_sec <= 900.0`, nếu ngoài khoảng ném `AudioValidationError` có chứa `"2 giây"` hoặc `"15 phút"`.
  - `metrics.py`:
    - Strip dấu câu ngoài rìa khi đếm từ thực, tính `wpm = round((word_count / duration_sec) * 60.0, 1)`.
    - Tìm khoảng lặng giữa `words[i].end` và `words[i+1].start` lớn hơn `1.0` giây (`LongPause(start, end, duration)`).
    - `speech_ratio = round(min(1.0, sum(max(0.0, w.end - w.start) for w in words) / duration_sec), 3)`.
    - Đếm từ đệm đơn (`um`, `uh`, `er`, `ah`, `like`, `actually`, `basically`) và cụm 2 từ (`you know`) trên chuỗi chữ thường đã bỏ dấu câu; chỉ giữ các mục có count `> 0`.
    - Lọc `low_confidence_words`: bỏ dấu câu thuần túy, bỏ `"a"`/`"i"` nếu `probability >= 0.35`, giữ mọi từ có `probability < 0.65`, sắp xếp `probability` tăng dần và cắt tối đa `25` mục.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_audio_and_metrics.py -v`
  - Expected: `3 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/services/__init__.py voice-evaluator/backend/app/services/audio.py voice-evaluator/backend/app/services/metrics.py voice-evaluator/backend/tests/test_audio_and_metrics.py
    git commit -m "feat(backend): add ffmpeg audio normalization and deterministic metrics"
    ```

---

### Task 3: Whisper Service (`mlx-whisper`) & Phrase/Pronunciation Timestamp Grounding

**Files:**
- Create: `voice-evaluator/backend/app/services/whisper_service.py`
- Create: `voice-evaluator/backend/app/services/matcher.py`
- Test: `voice-evaluator/backend/tests/test_whisper_and_matcher.py`

**Interfaces:**
- Consumes: `WordItem`, `LowConfidenceWord`, `PronunciationIssue`, `EvaluationFeedback` từ `app.models` (Task 1).
- Produces:
  - `EmptyTranscriptError(Exception)`
  - `TranscriptResult(BaseModel)` với `text: str`, `words: list[WordItem]`
  - `transcribe_audio(wav_path: Path, model_name: str) -> TranscriptResult`
  - `find_phrase_timestamps(phrase: str, words: list[WordItem]) -> tuple[float | None, float | None]`
  - `ground_pronunciation_issues(issues: list[PronunciationIssue], low_confidence_words: list[LowConfidenceWord]) -> list[PronunciationIssue]`
  - `attach_issue_timestamps(feedback: EvaluationFeedback, words: list[WordItem], low_confidence_words: list[LowConfidenceWord]) -> EvaluationFeedback`

- [ ] **Step 1: Viết các failing tests trong `voice-evaluator/backend/tests/test_whisper_and_matcher.py`**

```python
from pathlib import Path
import sys
import types
import pytest
from app.models import (
    EvaluationFeedback,
    EvaluationSummary,
    GrammarIssue,
    LowConfidenceWord,
    NaturalPhrasing,
    PronunciationIssue,
    ScoreBreakdown,
    WordItem,
)
from app.services.matcher import (
    attach_issue_timestamps,
    find_phrase_timestamps,
    ground_pronunciation_issues,
)
from app.services.whisper_service import EmptyTranscriptError, transcribe_audio


def test_transcribe_audio_empty_raises(monkeypatch, tmp_path: Path):
    fake_mlx = types.SimpleNamespace(
        transcribe=lambda path, path_or_hf_repo, language, word_timestamps: {"text": "   ", "segments": []}
    )
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake_mlx)
    with pytest.raises(EmptyTranscriptError):
        transcribe_audio(tmp_path / "silent.wav", "mlx-community/whisper-large-v3-turbo")


def test_find_phrase_timestamps_exact_and_fuzzy():
    words = [
        WordItem(index=0, word="Yesterday,", start=1.0, end=1.4, probability=0.9),
        WordItem(index=1, word="I", start=1.45, end=1.55, probability=0.95),
        WordItem(index=2, word="go", start=1.6, end=1.8, probability=0.9),
        WordItem(index=3, word="to", start=1.85, end=1.95, probability=0.9),
        WordItem(index=4, word="office.", start=2.0, end=2.4, probability=0.9),
    ]
    assert find_phrase_timestamps("I go to", words) == (1.45, 1.95)
    # Fuzzy match (minor inflection/punctuation difference)
    assert find_phrase_timestamps("I went to office", words) == (1.45, 2.4)
    assert find_phrase_timestamps("completely unrelated text", words) == (None, None)


def test_ground_pronunciation_issues_drops_hallucinations_and_pins_whisper_data():
    low_conf = [
        LowConfidenceWord(word="architecture", start=4.2, end=4.8, probability=0.41)
    ]
    llm_issues = [
        PronunciationIssue(word="Architecture", timestamp=99.0, confidence=0.99, ipa="/ˈɑːrkɪtektʃər/", tip="Stress first syllable"),
        PronunciationIssue(word="hallucinated", timestamp=12.0, confidence=0.10, ipa="/x/", tip="Fake"),
    ]
    grounded = ground_pronunciation_issues(llm_issues, low_conf)
    assert len(grounded) == 1
    assert grounded[0].timestamp == 4.2
    assert grounded[0].confidence == 0.41


def test_attach_issue_timestamps_updates_grammar_and_natural_phrasings():
    words = [
        WordItem(index=0, word="We", start=0.2, end=0.4, probability=0.95),
        WordItem(index=1, word="discuss", start=0.5, end=0.9, probability=0.85),
        WordItem(index=2, word="about", start=0.95, end=1.2, probability=0.88),
        WordItem(index=3, word="plan", start=1.25, end=1.6, probability=0.92),
    ]
    feedback = EvaluationFeedback(
        scores=ScoreBreakdown(pronunciation=80, grammar=75, vocabulary=80, fluency=80),
        summary=EvaluationSummary(overall_comment="Ok", strengths=["Clear"], improvements=["Preposition"]),
        grammar_issues=[GrammarIssue(original="discuss about plan", corrected="discuss the plan", explanation="No about", severity="moderate")],
        pronunciation_issues=[],
        natural_phrasings=[NaturalPhrasing(original="discuss about plan", improved="go over the plan", reason="More natural")],
        vocabulary_notes=[],
    )
    updated = attach_issue_timestamps(feedback, words, low_confidence_words=[])
    assert updated.grammar_issues[0].start_time == 0.5
    assert updated.grammar_issues[0].end_time == 1.6
    assert updated.natural_phrasings[0].start_time == 0.5
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_whisper_and_matcher.py -v`
  - Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Implement `whisper_service.py` và `matcher.py`**
  - `whisper_service.py`: Import `mlx_whisper` bên trong `transcribe_audio` (lazy import để test không đòi hỏi Apple GPU/model khi mock), gọi `mlx_whisper.transcribe(str(wav_path), path_or_hf_repo=model_name, language="en", word_timestamps=True)`, gom `words` từ các `segments[*]["words"]` đánh số `index` liên tiếp; nếu `text.strip()` rỗng hoặc `words` rỗng thì ném `EmptyTranscriptError("Không phát hiện được giọng nói tiếng Anh rõ ràng trong audio")`.
  - `matcher.py`:
    - Chuẩn hóa token (chữ thường, bỏ dấu câu ngoài rìa). Thử khớp dãy con liên tiếp trước; nếu không thấy, quét sliding window có độ dài từ `max(1, n-1)` đến `n+1` dùng `difflib.SequenceMatcher` chọn cửa sổ có `ratio >= 0.72` (ưu tiên cao nhất).
    - `ground_pronunciation_issues`: lập map theo từ chuẩn hóa (chữ thường, bỏ dấu câu) từ `low_confidence_words`; chỉ giữ issue khớp với map và ghi đè `timestamp = lc.start`, `confidence = lc.probability`.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_whisper_and_matcher.py -v`
  - Expected: `4 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/services/whisper_service.py voice-evaluator/backend/app/services/matcher.py voice-evaluator/backend/tests/test_whisper_and_matcher.py
    git commit -m "feat(backend): add mlx-whisper service and anti-hallucination timestamp matcher"
    ```

---

### Task 4: Ollama Evaluation Service, JSON Schema Enforcement, Weighted Scoring & Retry

**Files:**
- Create: `voice-evaluator/backend/app/services/ollama_service.py`
- Test: `voice-evaluator/backend/tests/test_ollama_service.py`

**Interfaces:**
- Consumes: `AcousticMetrics`, `EvaluationFeedback`, `FeedbackLanguage` từ `app.models` (Task 1).
- Produces:
  - `OllamaUnavailableError(Exception)`
  - `OllamaResponseError(Exception)`
  - `compute_overall_score(pronunciation: int, grammar: int, vocabulary: int, fluency: int) -> int`
  - `check_ollama_health(base_url: str, timeout: float = 3.0) -> tuple[bool, list[str], str | None]`
  - `evaluate_speech(transcript_text: str, metrics: AcousticMetrics, feedback_language: FeedbackLanguage, llm_model: str, base_url: str) -> EvaluationFeedback`

- [ ] **Step 1: Viết các failing tests trong `voice-evaluator/backend/tests/test_ollama_service.py`**

```python
import json
import httpx
import pytest
from app.models import AcousticMetrics, FeedbackLanguage, LowConfidenceWord
from app.services.ollama_service import (
    OllamaResponseError,
    OllamaUnavailableError,
    compute_overall_score,
    evaluate_speech,
)


def _sample_metrics() -> AcousticMetrics:
    return AcousticMetrics(
        wpm=118.0,
        pause_count=1,
        long_pauses=[],
        speech_ratio=0.78,
        filler_words={"um": 2},
        avg_word_confidence=0.84,
        low_confidence_words=[LowConfidenceWord(word="schedule", start=2.1, end=2.6, probability=0.51)],
    )


def _valid_payload() -> dict:
    return {
        "scores": {"pronunciation": 74, "grammar": 75, "vocabulary": 80, "fluency": 75},
        "summary": {"overall_comment": "Khá tốt", "strengths": ["Rõ ý"], "improvements": ["Thì quá khứ"]},
        "grammar_issues": [{"original": "I go", "corrected": "I went", "explanation": "Quá khứ", "severity": "moderate"}],
        "pronunciation_issues": [{"word": "schedule", "timestamp": 2.1, "confidence": 0.51, "ipa": "/ˈskedʒuːl/", "tip": "Đọc rõ âm /dʒ/"}],
        "natural_phrasings": [],
        "vocabulary_notes": [],
    }


def test_compute_overall_score_weights_and_clamping():
    assert compute_overall_score(74, 75, 80, 75) == 76
    assert compute_overall_score(120, -10, 100, 100) == 70


def test_evaluate_speech_retries_once_on_bad_json_and_sends_num_ctx(monkeypatch):
    calls = []
    responses = [
        {"message": {"content": "{not valid json"}},
        {"message": {"content": json.dumps(_valid_payload())}},
    ]

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json=None, timeout=None):
            calls.append(json)
            payload = responses[len(calls) - 1]
            return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeClient)
    fb = evaluate_speech("Yesterday I go to work.", _sample_metrics(), FeedbackLanguage.vi, "qwen2.5:14b", "http://localhost:11434")
    assert len(calls) == 2
    assert calls[0]["options"]["num_ctx"] == 8192
    assert fb.scores.grammar == 75


def test_evaluate_speech_raises_after_second_bad_json(monkeypatch):
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json=None, timeout=None):
            return httpx.Response(200, json={"message": {"content": "broken"}}, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeClient)
    with pytest.raises(OllamaResponseError):
        evaluate_speech("Hello", _sample_metrics(), FeedbackLanguage.en, "qwen2.5:14b", "http://localhost:11434")


def test_evaluate_speech_connection_error(monkeypatch):
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json=None, timeout=None):
            raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeClient)
    with pytest.raises(OllamaUnavailableError, match="localhost:11434"):
        evaluate_speech("Hello", _sample_metrics(), FeedbackLanguage.vi, "qwen2.5:14b", "http://localhost:11434")
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_ollama_service.py -v`
  - Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Implement `ollama_service.py`**
  - `compute_overall_score`: kẹp 4 giá trị vào `[0, 100]`, trả về `round(0.25 * p + 0.30 * g + 0.20 * v + 0.25 * f)`.
  - `check_ollama_health`: gọi `GET {base_url}/api/tags`, trích xuất danh sách `model["name"]`, trả về `(True, models, None)` hoặc `(False, [], "Không kết nối được Ollama tại localhost:11434...")`.
  - `evaluate_speech`: xây dựng prompt theo `feedback_language` (`vi` giải thích tiếng Việt + trích dẫn tiếng Anh; `en` hoàn toàn tiếng Anh), nhấn mạnh không trừ điểm oan vì accent tự nhiên và chỉ đánh dấu `pronunciation_issues` từ `low_confidence_words`; truyền `format=EvaluationFeedback.model_json_schema()`, `options={"temperature": 0.2, "num_ctx": 8192}`, timeout `180.0s`; parse với `EvaluationFeedback.model_validate_json()`, nếu lỗi `ValidationError`/`JSONDecodeError` thì append message nhắc sửa JSON schema và retry đúng `1` lần, lỗi lần 2 ném `OllamaResponseError`. Bắt `httpx.ConnectError`/`httpx.TimeoutException` ném `OllamaUnavailableError` kèm `"localhost:11434"`.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_ollama_service.py -v`
  - Expected: `4 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/services/ollama_service.py voice-evaluator/backend/tests/test_ollama_service.py
    git commit -m "feat(backend): add Ollama speech evaluator with JSON schema retry"
    ```

---

### Task 5: Sequential Background Worker & FastAPI REST API

**Files:**
- Create: `voice-evaluator/backend/app/worker.py`
- Create: `voice-evaluator/backend/app/main.py`
- Test: `voice-evaluator/backend/tests/test_api.py`

**Interfaces:**
- Consumes: `Settings`, `EvaluationRepository`, các models từ Task 1; `audio.py` & `metrics.py` từ Task 2; `whisper_service.py` & `matcher.py` từ Task 3; `ollama_service.py` từ Task 4.
- Produces:
  - `EvaluationWorker(repo: EvaluationRepository, settings: Settings, ...)` với `start()`, `stop()`, `enqueue_full(eval_id: str)`, `enqueue_reevaluate(eval_id: str, feedback_language: FeedbackLanguage, llm_model: str)`
  - `create_app(settings: Settings | None = None) -> FastAPI` (và biến module-level `app = create_app()`) với các endpoints:
    - `GET /api/health -> HealthResponse`
    - `POST /api/evaluations -> EvaluationRecord` (`202`)
    - `GET /api/evaluations -> list[EvaluationListItem]` (`?q=`)
    - `GET /api/evaluations/{eval_id} -> EvaluationRecord`
    - `GET /api/evaluations/{eval_id}/audio -> FileResponse` (hỗ trợ HTTP `Range`)
    - `POST /api/evaluations/{eval_id}/re-evaluate -> EvaluationRecord` (`202`)
    - `DELETE /api/evaluations/{eval_id}` (`204`)

- [ ] **Step 1: Viết các failing tests trong `voice-evaluator/backend/tests/test_api.py`**

```python
from pathlib import Path
import time
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.models import (
    EvaluationFeedback,
    EvaluationSummary,
    PronunciationIssue,
    ScoreBreakdown,
    WordItem,
)
from app.services.whisper_service import TranscriptResult


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        audio_dir=tmp_path / "audio",
        db_path=tmp_path / "app.db",
    )


def test_full_evaluation_lifecycle_range_reevaluate_and_delete(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("app.worker.convert_to_wav_and_probe", lambda src, dst: (dst.write_bytes(b"RIFF"), 8.0)[1])
    monkeypatch.setattr(
        "app.worker.transcribe_audio",
        lambda wav, model: TranscriptResult(
            text="Yesterday I go home.",
            words=[
                WordItem(index=0, word="Yesterday", start=0.2, end=0.7, probability=0.45),
                WordItem(index=1, word="I", start=0.8, end=0.9, probability=0.95),
                WordItem(index=2, word="go", start=1.0, end=1.2, probability=0.90),
                WordItem(index=3, word="home.", start=1.3, end=1.7, probability=0.92),
            ],
        ),
    )
    monkeypatch.setattr(
        "app.worker.evaluate_speech",
        lambda text, metrics, lang, model, url: EvaluationFeedback(
            scores=ScoreBreakdown(pronunciation=80, grammar=70, vocabulary=80, fluency=80),
            summary=EvaluationSummary(overall_comment=f"Lang={lang.value}", strengths=["Good"], improvements=["Tense"]),
            grammar_issues=[],
            pronunciation_issues=[PronunciationIssue(word="Yesterday", timestamp=0.0, confidence=0.0, ipa="/ˈjestərdeɪ/", tip="Clear ending")],
            natural_phrasings=[],
            vocabulary_notes=[],
        ),
    )
    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, ["qwen2.5:14b"], None))

    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["ollama_connected"] is True

        resp = client.post(
            "/api/evaluations",
            files={"file": ("clip.mp3", b"0123456789abcdef" * 4, "audio/mpeg")},
            data={"feedback_language": "vi"},
        )
        assert resp.status_code == 202
        eval_id = resp.json()["id"]

        for _ in range(30):
            detail = client.get(f"/api/evaluations/{eval_id}").json()
            if detail["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)

        assert detail["status"] == "completed"
        assert detail["score_overall"] == 77
        assert detail["evaluation"]["pronunciation_issues"][0]["timestamp"] == 0.2

        audio_range = client.get(f"/api/evaluations/{eval_id}/audio", headers={"Range": "bytes=0-9"})
        assert audio_range.status_code == 206
        assert len(audio_range.content) == 10

        re_resp = client.post(f"/api/evaluations/{eval_id}/re-evaluate", json={"feedback_language": "en", "llm_model": "qwen2.5:7b"})
        assert re_resp.status_code == 202
        for _ in range(30):
            detail2 = client.get(f"/api/evaluations/{eval_id}").json()
            if detail2["status"] == "completed" and detail2["feedback_language"] == "en":
                break
            time.sleep(0.05)
        assert detail2["evaluation"]["summary"]["overall_comment"] == "Lang=en"

        del_resp = client.delete(f"/api/evaluations/{eval_id}")
        assert del_resp.status_code == 204
        assert client.get(f"/api/evaluations/{eval_id}").status_code == 404
        assert list((tmp_path / "audio").glob("*")) == []


def test_upload_validation_and_offline_ollama(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (False, [], "Ollama offline"))
    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        assert client.get("/api/health").json()["ollama_connected"] is False
        bad = client.post("/api/evaluations", files={"file": ("bad.txt", b"hello", "text/plain")})
        assert bad.status_code == 400
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_api.py -v`
  - Expected: FAIL với `ModuleNotFoundError`.

- [ ] **Step 3: Implement `worker.py` và `main.py`**
  - `worker.py`: `EvaluationWorker` dùng `asyncio.Queue` chạy trong `asyncio.create_task`. Các hàm blocking (`ffmpeg`, `mlx-whisper`, `httpx` sync) chạy qua `asyncio.to_thread(...)` để không block event loop khi poll.
    - Job full: cập nhật `converting` → `convert_to_wav_and_probe` vào file WAV tạm → `transcribing` → `transcribe_audio` + `compute_metrics` + `save_transcription` → `evaluating` → `evaluate_speech` + `attach_issue_timestamps(feedback, words, metrics.low_confidence_words)` + `compute_overall_score` + `save_evaluation`. Bắt ngoại lệ lưu `failed` + `error_message` (không làm crash worker loop); luôn xóa file WAV tạm trong `finally`.
    - Job re-evaluate: đọc bản ghi đã có `transcript_text`, `words` & `metrics`, cập nhật `evaluating`, chạy lại `evaluate_speech` + `attach_issue_timestamps(feedback, words, metrics.low_confidence_words)` + `compute_overall_score` + `save_evaluation`.
  - `main.py`:
    - `lifespan`: `settings.ensure_dirs()`, `repo.init_db()`, `repo.mark_stale_jobs_failed()`, khởi động `worker.start()`, shutdown gọi `worker.stop()`.
    - `POST /api/evaluations`: đọc stream upload kiểm tra vượt `50 MB` trả `413`; validate extension trả `400`; nếu `title` trống đặt `"Practice YYYY-MM-DD HH:MM"`; lưu file gốc vào `audio_dir / f"{eval_id}{ext}"`, `repo.create(...)`, `worker.enqueue_full(eval_id)`.
    - `GET /api/evaluations/{eval_id}/audio`: dùng `FileResponse(path, media_type=...)` (Starlette/FastAPI `FileResponse` hỗ trợ HTTP `Range` `206` mặc định khi file tồn tại).
    - `POST /api/evaluations/{eval_id}/re-evaluate`: kiểm tra `transcript_text` và `metrics` đã có (`400` nếu chưa), chuyển status sang `queued` và `worker.enqueue_reevaluate(...)`.

- [ ] **Step 4: Chạy toàn bộ test backend xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests -v`
  - Expected: Tất cả tests trong `tests/` đều `PASS`.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/worker.py voice-evaluator/backend/app/main.py voice-evaluator/backend/tests/test_api.py
    git commit -m "feat(backend): add sequential evaluation worker and FastAPI REST API"
    ```

---

### Task 6: Frontend Scaffold, API Client, Header Health Bar & Home Page (Recorder + Uploader + Live Progress)

**Files:**
- Create: `voice-evaluator/frontend/package.json`
- Create: `voice-evaluator/frontend/tsconfig.json`
- Create: `voice-evaluator/frontend/vite.config.ts`
- Create: `voice-evaluator/frontend/index.html`
- Create: `voice-evaluator/frontend/src/index.css`
- Create: `voice-evaluator/frontend/src/types/evaluation.ts`
- Create: `voice-evaluator/frontend/src/api/client.ts`
- Create: `voice-evaluator/frontend/src/components/Header.tsx`
- Create: `voice-evaluator/frontend/src/components/AudioRecorder.tsx`
- Create: `voice-evaluator/frontend/src/components/AudioUploader.tsx`
- Create: `voice-evaluator/frontend/src/pages/HomePage.tsx`
- Test: `voice-evaluator/frontend/src/pages/HomePage.test.tsx`

**Interfaces:**
- Consumes: Các REST endpoints từ Task 5 (`/api/health`, `POST /api/evaluations`, `GET /api/evaluations/{id}`).
- Produces:
  - TypeScript types trong `src/types/evaluation.ts` khớp schema backend.
  - `src/api/client.ts`: `getHealth()`, `createEvaluation(formData)`, `getEvaluation(id)`, `listEvaluations(q?)`, `reEvaluate(id, payload)`, `deleteEvaluation(id)`, `getAudioUrl(id)`.
  - `Header`, `AudioRecorder`, `AudioUploader`, `HomePage`.

- [ ] **Step 1: Khởi tạo `package.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, `src/types/evaluation.ts`, `src/api/client.ts`**
  - `package.json` với `react`, `react-dom`, `react-router-dom`, `typescript`, `vite`, `@vitejs/plugin-react`, `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`, `@testing-library/user-event`.
  - `vite.config.ts`: proxy `/api` → `http://127.0.0.1:8000` và cấu hình Vitest (`environment: 'jsdom'`, `globals: true`).
  - `src/types/evaluation.ts` định nghĩa `EvaluationStatus`, `FeedbackLanguage`, `WordItem`, `AcousticMetrics`, `EvaluationFeedback`, `EvaluationRecord`, `EvaluationListItem`, `HealthResponse`.
  - `src/api/client.ts` implement các hàm fetch `/api/...` (parse lỗi JSON `detail` thành `Error(message)` dễ đọc).

- [ ] **Step 2: Viết failing tests trong `voice-evaluator/frontend/src/pages/HomePage.test.tsx`**

```tsx
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { HomePage } from './HomePage';
import * as client from '../api/client';

describe('HomePage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('shows offline warning when Ollama is disconnected and rejects >50MB file', async () => {
    vi.spyOn(client, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: false,
      ollama_models: [],
      default_llm_model: 'qwen2.5:14b',
      error: 'Chưa kết nối được Ollama tại localhost:11434',
    });
    const user = userEvent.setup();
    render(<MemoryRouter><HomePage /></MemoryRouter>);

    expect(await screen.findByText(/localhost:11434/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Tải file ghi âm/i }));

    const bigFile = new File([new Uint8Array(10)], 'huge.mp3', { type: 'audio/mpeg' });
    Object.defineProperty(bigFile, 'size', { value: 51 * 1024 * 1024 });
    const input = screen.getByTestId('audio-file-input');
    await user.upload(input, bigFile);

    expect(await screen.findByText(/50 MB/i)).toBeInTheDocument();
  });

  it('submits file and polls 3-step progress until completed', async () => {
    vi.spyOn(client, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: true,
      ollama_models: ['qwen2.5:14b'],
      default_llm_model: 'qwen2.5:14b',
      error: null,
    });
    vi.spyOn(client, 'createEvaluation').mockResolvedValue({
      id: 'eval-99',
      status: 'queued',
    } as any);
    const getEvalSpy = vi
      .spyOn(client, 'getEvaluation')
      .mockResolvedValueOnce({ id: 'eval-99', status: 'transcribing' } as any)
      .mockResolvedValueOnce({ id: 'eval-99', status: 'completed' } as any);

    const user = userEvent.setup();
    render(<MemoryRouter><HomePage /></MemoryRouter>);
    await user.click(screen.getByRole('button', { name: /Tải file ghi âm/i }));

    const file = new File(['audio'], 'test.mp3', { type: 'audio/mpeg' });
    await user.upload(screen.getByTestId('audio-file-input'), file);
    await user.click(screen.getByRole('button', { name: /Phân tích & Chấm điểm/i }));

    await waitFor(() => expect(getEvalSpy).toHaveBeenCalledTimes(2), { timeout: 3000 });
  });
});
```

- [ ] **Step 3: Chạy test để xác nhận FAIL**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/HomePage.test.tsx`
  - Expected: FAIL (component chưa tồn tại).

- [ ] **Step 4: Implement `Header.tsx`, `AudioRecorder.tsx`, `AudioUploader.tsx`, `HomePage.tsx` và `index.css`**
  - `Header.tsx`: hiển thị tên app, link `Đánh giá mới` (`/`), `Lịch sử` (`/history`), và chấm trạng thái Ollama từ `health`.
  - `AudioRecorder.tsx`: dùng `navigator.mediaDevices.getUserMedia({ audio: true })` + `MediaRecorder` + `AnalyserNode` vẽ sóng âm đơn giản lên `<canvas>`, đồng hồ đếm thời gian, tự dừng ở `15:00`, hiển thị cảnh báo nhẹ nếu `> 05:00`, cho nghe lại audio blob vừa thu và nút thu lại.
  - `AudioUploader.tsx`: hỗ trợ kéo-thả và `<input type="file" data-testid="audio-file-input" accept=".mp3,.wav,.m4a,.webm,.ogg">`, chặn file `> 50 MB` với thông báo lỗi rõ ràng, đọc metadata `<audio>` để cảnh báo nhẹ nếu thời lượng `> 5 phút`.
  - `HomePage.tsx`: tự gọi `getHealth()` khi mount (hoặc nhận qua prop tùy chọn); 2 tab đầu vào (`Thu âm trực tiếp` và `Tải file ghi âm`), ô Tiêu đề tùy chọn, công tắc Ngôn ngữ giải thích (`Tiếng Việt` / `English`), dropdown chọn Model LLM từ `health.ollama_models`, banner cảnh báo khi `ollama_connected === false`, nút **Phân tích & Chấm điểm**, và khối tiến trình 3 bước (`Chuẩn hóa âm thanh` → `Nhận diện giọng nói` → `Chấm điểm & Sửa lỗi`) poll mỗi `1200ms` rồi điều hướng sang `/evaluations/${id}` khi `completed` (hoặc hiển thị `error_message` nếu `failed`).

- [ ] **Step 5: Chạy test xác nhận PASS và Commit**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/HomePage.test.tsx`
  - Expected: `2 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/frontend
    git commit -m "feat(frontend): add HomePage with audio recorder, uploader and live progress"
    ```

---

### Task 7: Evaluation Result Page (Scores, Audio-Synced Interactive Transcript & Feedback Tabs)

**Files:**
- Create: `voice-evaluator/frontend/src/components/ScoreSummary.tsx`
- Create: `voice-evaluator/frontend/src/components/InteractiveTranscript.tsx`
- Create: `voice-evaluator/frontend/src/components/FeedbackTabs.tsx`
- Create: `voice-evaluator/frontend/src/pages/ResultPage.tsx`
- Test: `voice-evaluator/frontend/src/pages/ResultPage.test.tsx`

**Interfaces:**
- Consumes: `EvaluationRecord`, `WordItem`, `getEvaluation`, `reEvaluate`, `getAudioUrl`, `getHealth` từ Task 6.
- Produces: `ScoreSummary`, `InteractiveTranscript`, `FeedbackTabs`, `ResultPage`.

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/frontend/src/pages/ResultPage.test.tsx`**

```tsx
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { ResultPage } from './ResultPage';
import * as client from '../api/client';

const mockRecord: any = {
  id: 'eval-1',
  title: 'Standup Practice',
  audio_filename: 'standup.mp3',
  duration_sec: 45,
  status: 'completed',
  feedback_language: 'vi',
  whisper_model: 'mlx-community/whisper-large-v3-turbo',
  llm_model: 'qwen2.5:14b',
  transcript_text: 'Yesterday I go to office',
  words: [
    { index: 0, word: 'Yesterday', start: 0.2, end: 0.7, probability: 0.92 },
    { index: 1, word: 'I', start: 0.8, end: 0.9, probability: 0.95 },
    { index: 2, word: 'go', start: 1.0, end: 1.3, probability: 0.91 },
    { index: 3, word: 'to', start: 1.35, end: 1.5, probability: 0.90 },
    { index: 4, word: 'office', start: 1.55, end: 2.1, probability: 0.48 },
  ],
  metrics: {
    wpm: 118,
    pause_count: 1,
    long_pauses: [{ start: 2.2, end: 3.4, duration: 1.2 }],
    speech_ratio: 0.78,
    filler_words: { um: 2 },
    avg_word_confidence: 0.83,
    low_confidence_words: [{ word: 'office', start: 1.55, end: 2.1, probability: 0.48 }],
  },
  evaluation: {
    scores: { pronunciation: 74, grammar: 75, vocabulary: 80, fluency: 75 },
    summary: { overall_comment: 'Khá ổn', strengths: ['Tự tin'], improvements: ['Thì quá khứ'] },
    grammar_issues: [{ original: 'I go', corrected: 'I went', explanation: 'Quá khứ đơn', severity: 'moderate', start_time: 0.8, end_time: 1.3 }],
    pronunciation_issues: [{ word: 'office', timestamp: 1.55, confidence: 0.48, ipa: '/ˈɔːfɪs/', tip: 'Rõ âm /s/ cuối' }],
    natural_phrasings: [{ original: 'go to office', improved: 'headed into the office', reason: 'Tự nhiên hơn', start_time: 1.0, end_time: 2.1 }],
    vocabulary_notes: [{ phrase: 'office', type: 'good', suggestion: 'workplace', explanation: 'Phù hợp ngữ cảnh' }],
  },
  score_overall: 76,
  created_at: '2026-12-03T15:00:00Z',
};

describe('ResultPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(client, 'getEvaluation').mockResolvedValue(mockRecord);
    vi.spyOn(client, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: true,
      ollama_models: ['qwen2.5:14b', 'qwen2.5:7b'],
      default_llm_model: 'qwen2.5:14b',
      error: null,
    });
  });

  it('renders scores, seeks audio on word & issue timestamp click, switches tabs, and triggers re-evaluate', async () => {
    const reEvalSpy = vi.spyOn(client, 'reEvaluate').mockResolvedValue({ ...mockRecord, status: 'queued' });
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/evaluations/eval-1']}>
        <Routes>
          <Route path="/evaluations/:id" element={<ResultPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('76')).toBeInTheDocument();
    expect(screen.getByText(/118 WPM/i)).toBeInTheDocument();

    const audio = screen.getByTestId('result-audio-player') as HTMLAudioElement;
    audio.play = vi.fn().mockResolvedValue(undefined);

    await user.click(screen.getByRole('button', { name: /office/i }));
    expect(audio.currentTime).toBeCloseTo(1.55, 2);

    await user.click(screen.getByRole('tab', { name: /Phát âm/i }));
    expect(screen.getByText(/\/ˈɔːfɪs\//)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Diễn đạt tự nhiên/i }));
    expect(screen.getByText(/headed into the office/i)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Từ vựng/i }));
    expect(screen.getByText(/workplace/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Chấm lại/i }));
    expect(reEvalSpy).toHaveBeenCalledWith('eval-1', expect.objectContaining({ feedback_language: 'vi' }));
  });
});
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/ResultPage.test.tsx`
  - Expected: FAIL.

- [ ] **Step 3: Implement `ScoreSummary.tsx`, `InteractiveTranscript.tsx`, `FeedbackTabs.tsx` và `ResultPage.tsx`**
  - `ScoreSummary.tsx`: Vòng tròn điểm tổng `0–100`, 4 thanh tiến trình thành phần (`Phát âm`, `Ngữ pháp`, `Từ vựng`, `Độ trôi chảy`), dải chỉ số (`WPM`, `Thời lượng`, `Ngắt dài`, `Từ đệm`), và tóm tắt điểm mạnh/cần cải thiện.
  - `InteractiveTranscript.tsx`: Render từng `WordItem` thành `<button>` click được (`onSeek(word.start)`). Tô nổi từ đang phát theo `currentTime`, tô nền vàng nhạt cho từ nằm trong `low_confidence_words`, gạch chân đỏ cho các từ rơi vào `[issue.start_time, issue.end_time]` của `grammar_issues` (kèm `title` tooltip sửa lỗi).
  - `FeedbackTabs.tsx`: 4 tab (`role="tab"`) cho Ngữ pháp, Phát âm, Diễn đạt tự nhiên, Từ vựng; mỗi thẻ có nút nhảy tới `timestamp` / `start_time` tương ứng.
  - `ResultPage.tsx`: Tải dữ liệu theo `:id` (nếu job đang chạy dở thì tự poll tới khi xong); gắn `<audio ref={audioRef} data-testid="result-audio-player" controls src={getAudioUrl(id)} onTimeUpdate={...} />`; tích hợp thanh **Chấm lại** cho phép chọn `feedback_language` / `llm_model` mới gọi `reEvaluate` và poll kết quả mới.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/ResultPage.test.tsx`
  - Expected: `1 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/frontend/src/components/ScoreSummary.tsx voice-evaluator/frontend/src/components/InteractiveTranscript.tsx voice-evaluator/frontend/src/components/FeedbackTabs.tsx voice-evaluator/frontend/src/pages/ResultPage.tsx voice-evaluator/frontend/src/pages/ResultPage.test.tsx
    git commit -m "feat(frontend): add ResultPage with audio-synced transcript and feedback tabs"
    ```

---

### Task 8: History & Progress Page, App Routing & Build Verification

**Files:**
- Create: `voice-evaluator/frontend/src/components/ProgressChart.tsx`
- Create: `voice-evaluator/frontend/src/pages/HistoryPage.tsx`
- Create: `voice-evaluator/frontend/src/App.tsx`
- Create: `voice-evaluator/frontend/src/main.tsx`
- Test: `voice-evaluator/frontend/src/pages/HistoryPage.test.tsx`

**Interfaces:**
- Consumes: `listEvaluations`, `deleteEvaluation`, `getHealth` từ Task 6; `HomePage` (Task 6); `ResultPage` (Task 7).
- Produces: `ProgressChart`, `HistoryPage`, `App`, full runnable application.

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/frontend/src/pages/HistoryPage.test.tsx`**

```tsx
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { HistoryPage } from './HistoryPage';
import * as client from '../api/client';

describe('HistoryPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders progress chart, searches evaluations, and deletes an entry', async () => {
    const items = [
      { id: '1', title: 'Standup 1', duration_sec: 60, status: 'completed', score_overall: 70, score_pronunciation: 68, score_grammar: 72, score_vocabulary: 70, score_fluency: 70, created_at: '2026-12-01T10:00:00Z' },
      { id: '2', title: 'Standup 2', duration_sec: 90, status: 'completed', score_overall: 78, score_pronunciation: 76, score_grammar: 80, score_vocabulary: 78, score_fluency: 78, created_at: '2026-12-03T10:00:00Z' },
    ] as any[];
    const listSpy = vi.spyOn(client, 'listEvaluations').mockResolvedValue(items);
    const delSpy = vi.spyOn(client, 'deleteEvaluation').mockResolvedValue(undefined);
    const user = userEvent.setup();

    render(<MemoryRouter><HistoryPage /></MemoryRouter>);
    expect(await screen.findByText('Standup 1')).toBeInTheDocument();
    expect(screen.getByTestId('progress-chart')).toBeInTheDocument();

    const searchInput = screen.getByPlaceholderText(/Tìm kiếm/i);
    await user.type(searchInput, 'Standup 2');
    await waitFor(() => expect(listSpy).toHaveBeenLastCalledWith('Standup 2'));

    const deleteButtons = screen.getAllByRole('button', { name: /Xóa/i });
    await user.click(deleteButtons[0]);
    expect(delSpy).toHaveBeenCalledWith('1');
  });
});
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `cd voice-evaluator/frontend && npm test -- --run src/pages/HistoryPage.test.tsx`
  - Expected: FAIL.

- [ ] **Step 3: Implement `ProgressChart.tsx`, `HistoryPage.tsx`, `App.tsx`, `main.tsx`**
  - `ProgressChart.tsx`: Biểu đồ đường SVG nhẹ (không cần thư viện nặng bên ngoài) hiển thị điểm tổng và tùy chọn bật/tắt 4 thành phần cho các bài `completed` theo thứ tự thời gian tăng dần; xử lý đẹp cho `0` bài (empty state), `1` bài (chấm điểm đơn), và `N` bài.
  - `HistoryPage.tsx`: Ô tìm kiếm debounce gọi `listEvaluations(q)`, danh sách các bài đã chấm (tiêu đề, ngày giờ, thời lượng, điểm tổng, trạng thái) với nút `Xem` (tới `/evaluations/:id`) và `Xóa` (gọi `deleteEvaluation` và cập nhật lại danh sách/biểu đồ).
  - `App.tsx` & `main.tsx`: Bọc `BrowserRouter`, hiển thị `Header` (tự lấy `getHealth`), và khai báo `Routes` cho `/`, `/evaluations/:id`, `/history`.

- [ ] **Step 4: Chạy toàn bộ test suite Backend + Frontend + Production Build và Commit**
  - Run backend tests: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests -v` → Expected: all pass.
  - Run frontend tests: `cd voice-evaluator/frontend && npm test -- --run` → Expected: all pass.
  - Run frontend production build: `cd voice-evaluator/frontend && npm run build` → Expected: `dist/` builds cleanly with zero TypeScript/Vite errors.
  - Commit:
    ```bash
    git add voice-evaluator/frontend/src/components/ProgressChart.tsx voice-evaluator/frontend/src/pages/HistoryPage.tsx voice-evaluator/frontend/src/pages/HistoryPage.test.tsx voice-evaluator/frontend/src/App.tsx voice-evaluator/frontend/src/main.tsx
    git commit -m "feat(frontend): add HistoryPage, ProgressChart and app routing"
    ```
