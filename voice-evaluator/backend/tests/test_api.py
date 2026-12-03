from pathlib import Path
import time
from fastapi.testclient import TestClient
from app.config import Settings
from app.db import EvaluationRepository
from app.main import create_app
from app.models import (
    EvaluationFeedback,
    EvaluationStatus,
    EvaluationSummary,
    FeedbackLanguage,
    PronunciationIssue,
    ScoreBreakdown,
    WordItem,
)
from app.services.audio import AudioValidationError
from app.services.ollama_service import OllamaUnavailableError
from app.services.whisper_service import EmptyTranscriptError, TranscriptResult


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        audio_dir=tmp_path / "audio",
        db_path=tmp_path / "app.db",
    )


def test_full_evaluation_lifecycle_range_reevaluate_and_delete(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        "app.worker.convert_to_wav_and_probe",
        lambda src, dst: (dst.write_bytes(b"RIFF"), 8.0)[1],
    )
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
            summary=EvaluationSummary(
                overall_comment=f"Lang={lang.value}",
                strengths=["Good"],
                improvements=["Tense"],
            ),
            grammar_issues=[],
            pronunciation_issues=[
                PronunciationIssue(
                    word="Yesterday",
                    timestamp=0.0,
                    confidence=0.0,
                    ipa="/ˈjestərdeɪ/",
                    tip="Clear ending",
                )
            ],
            natural_phrasings=[],
            vocabulary_notes=[],
        ),
    )
    monkeypatch.setattr(
        "app.main.check_ollama_health",
        lambda url: (True, ["qwen2.5:14b", "qwen2.5:7b"], None),
    )

    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["ollama_connected"] is True
        assert "qwen2.5:14b" in health["ollama_models"]

        resp = client.post(
            "/api/evaluations",
            files={"file": ("clip.mp3", b"0123456789abcdef" * 4, "audio/mpeg")},
            data={"feedback_language": "vi", "title": "Standup Clip"},
        )
        assert resp.status_code == 202
        created = resp.json()
        eval_id = created["id"]
        assert created["title"] == "Standup Clip"
        assert created["status"] == "queued"

        detail = {}
        for _ in range(40):
            detail = client.get(f"/api/evaluations/{eval_id}").json()
            if detail["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)

        assert detail["status"] == "completed"
        assert detail["score_overall"] == 77
        assert detail["evaluation"]["pronunciation_issues"][0]["timestamp"] == 0.2
        assert detail["evaluation"]["pronunciation_issues"][0]["confidence"] == 0.45

        listed = client.get("/api/evaluations", params={"q": "Yesterday"}).json()
        assert len(listed) == 1
        assert listed[0]["id"] == eval_id
        assert client.get("/api/evaluations", params={"q": "nomatch"}).json() == []

        audio_range = client.get(
            f"/api/evaluations/{eval_id}/audio",
            headers={"Range": "bytes=0-9"},
        )
        assert audio_range.status_code == 206
        assert len(audio_range.content) == 10

        re_resp = client.post(
            f"/api/evaluations/{eval_id}/re-evaluate",
            json={"feedback_language": "en", "llm_model": "qwen2.5:7b"},
        )
        assert re_resp.status_code == 202
        assert re_resp.json()["status"] == "queued"

        detail2 = {}
        for _ in range(40):
            detail2 = client.get(f"/api/evaluations/{eval_id}").json()
            if detail2["status"] == "completed" and detail2["feedback_language"] == "en":
                break
            time.sleep(0.05)

        assert detail2["status"] == "completed"
        assert detail2["llm_model"] == "qwen2.5:7b"
        assert detail2["evaluation"]["summary"]["overall_comment"] == "Lang=en"

        del_resp = client.delete(f"/api/evaluations/{eval_id}")
        assert del_resp.status_code == 204
        assert client.get(f"/api/evaluations/{eval_id}").status_code == 404
        assert list((tmp_path / "audio").glob("*")) == []


def test_upload_validation_and_offline_ollama(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        "app.main.check_ollama_health",
        lambda url: (False, [], "Ollama offline"),
    )
    monkeypatch.setattr("app.main.MAX_FILE_SIZE_BYTES", 32)

    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["ollama_connected"] is False
        assert health["error"] == "Ollama offline"

        bad_ext = client.post(
            "/api/evaluations",
            files={"file": ("bad.txt", b"hello", "text/plain")},
        )
        assert bad_ext.status_code == 400

        empty = client.post(
            "/api/evaluations",
            files={"file": ("empty.mp3", b"", "audio/mpeg")},
        )
        assert empty.status_code == 400

        too_big = client.post(
            "/api/evaluations",
            files={"file": ("big.mp3", b"x" * 64, "audio/mpeg")},
        )
        assert too_big.status_code == 413
        assert list((tmp_path / "audio").glob("*")) == []


def test_worker_handles_failures_without_crashing_and_cleans_temp_wav(monkeypatch, tmp_path: Path):
    temp_wavs: list[Path] = []
    mode = {"step": "short_audio"}

    def fake_convert(src: Path, dst: Path) -> float:
        temp_wavs.append(dst)
        dst.write_bytes(b"RIFF")
        if mode["step"] == "short_audio":
            raise AudioValidationError("Audio quá ngắn (1.0s). Thời lượng tối thiểu là 2 giây.")
        return 6.0

    def fake_transcribe(wav: Path, model: str) -> TranscriptResult:
        if mode["step"] == "empty_transcript":
            raise EmptyTranscriptError("Không phát hiện được giọng nói tiếng Anh rõ ràng trong audio")
        return TranscriptResult(
            text="Hello team.",
            words=[
                WordItem(index=0, word="Hello", start=0.1, end=0.5, probability=0.95),
                WordItem(index=1, word="team.", start=0.6, end=1.0, probability=0.94),
            ],
        )

    def fake_evaluate(text, metrics, lang, model, url):
        if mode["step"] == "ollama_down":
            raise OllamaUnavailableError("Không kết nối được Ollama tại http://localhost:11434.")
        return EvaluationFeedback(
            scores=ScoreBreakdown(pronunciation=80, grammar=80, vocabulary=80, fluency=80),
            summary=EvaluationSummary(overall_comment="Good", strengths=["Clear"], improvements=[]),
        )

    monkeypatch.setattr("app.worker.convert_to_wav_and_probe", fake_convert)
    monkeypatch.setattr("app.worker.transcribe_audio", fake_transcribe)
    monkeypatch.setattr("app.worker.evaluate_speech", fake_evaluate)
    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, ["qwen2.5:14b"], None))

    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        for expected_step, expected_substr in [
            ("short_audio", "2 giây"),
            ("empty_transcript", "Không phát hiện"),
            ("ollama_down", "localhost:11434"),
        ]:
            mode["step"] = expected_step
            resp = client.post(
                "/api/evaluations",
                files={"file": ("clip.wav", b"12345678", "audio/wav")},
            )
            assert resp.status_code == 202
            eid = resp.json()["id"]
            detail = {}
            for _ in range(40):
                detail = client.get(f"/api/evaluations/{eid}").json()
                if detail["status"] in ("completed", "failed"):
                    break
                time.sleep(0.05)
            assert detail["status"] == "failed"
            assert expected_substr in (detail["error_message"] or "")

        # Worker loop must still be alive to complete a subsequent valid job
        mode["step"] = "ok"
        ok_resp = client.post(
            "/api/evaluations",
            files={"file": ("good.webm", b"12345678", "audio/webm")},
        )
        assert ok_resp.status_code == 202
        ok_id = ok_resp.json()["id"]
        ok_detail = {}
        for _ in range(40):
            ok_detail = client.get(f"/api/evaluations/{ok_id}").json()
            if ok_detail["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert ok_detail["status"] == "completed"
        assert ok_detail["title"].startswith("Practice ")

    assert len(temp_wavs) == 4
    assert all(not p.exists() for p in temp_wavs)


def test_startup_marks_stale_jobs_failed_and_not_found_errors(monkeypatch, tmp_path: Path):
    settings = _make_settings(tmp_path)
    settings.ensure_dirs()
    repo = EvaluationRepository(settings.db_path)
    repo.init_db()
    audio_file = settings.audio_dir / "stale-1.mp3"
    audio_file.write_bytes(b"audio")
    repo.create(
        eval_id="stale-1",
        title="Interrupted job",
        audio_filename="stale-1.mp3",
        audio_path=str(audio_file),
        feedback_language=FeedbackLanguage.vi,
        whisper_model=settings.whisper_model,
        llm_model=settings.default_llm_model,
    )
    repo.update_status("stale-1", EvaluationStatus.transcribing)

    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, [], None))
    app = create_app(settings)
    with TestClient(app) as client:
        stale = client.get("/api/evaluations/stale-1").json()
        assert stale["status"] == "failed"
        assert stale["error_message"]

        # Cannot re-evaluate without transcript
        re_bad = client.post("/api/evaluations/stale-1/re-evaluate", json={"feedback_language": "vi"})
        assert re_bad.status_code == 400

        assert client.get("/api/evaluations/missing/audio").status_code == 404
        assert client.post("/api/evaluations/missing/re-evaluate", json={"feedback_language": "en"}).status_code == 404
        assert client.delete("/api/evaluations/missing").status_code == 404
