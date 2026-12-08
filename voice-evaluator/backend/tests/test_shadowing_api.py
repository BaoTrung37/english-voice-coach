from pathlib import Path
import time
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import FeedbackLanguage, WordItem
from app.services.whisper_service import TranscriptResult
from app.shadowing_db import ShadowingRepository
from app.shadowing_models import (
    ShadowingAttemptStatus,
    ShadowingFeedback,
    ShadowingMaterialStatus,
    ShadowingRhythmFeedback,
    ShadowingSentence,
    ShadowingSourceType,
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


def test_shadowing_text_material_sentence_edit_short_attempt_range_and_delete(
    monkeypatch, tmp_path: Path
):
    def fake_tts(sentences, voice_id, out_wav: Path, kokoro_dir: Path):
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        out_wav.write_bytes(b"RIFF0123456789")
        return (
            [ShadowingSentence(index=0, text=sentences[0], start=0.0, end=1.0, words=[])],
            1.0,
            120.0,
        )

    convert_kwargs: list[dict] = []

    def fake_convert(src: Path, dst: Path, **kw):
        convert_kwargs.append(kw)
        dst.write_bytes(b"RIFF")
        return 0.9

    monkeypatch.setattr("app.worker.synthesize_sentences_audio", fake_tts)
    monkeypatch.setattr("app.worker.convert_to_wav_and_probe", fake_convert)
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
            summary=ShadowingSummary(
                overall_comment="Good", strengths=["Clear"], improvements=[]
            ),
            pronunciation_tips=[],
            rhythm_feedback=ShadowingRhythmFeedback(
                pace_comparison="good", comment="Matches pace", tips=[]
            ),
        ),
    )
    monkeypatch.setattr(
        "app.main.check_ollama_health", lambda url: (True, ["qwen2.5:14b"], None)
    )
    monkeypatch.setattr("app.main.detect_tts_engine", lambda d: "macos_say")

    with TestClient(create_app(_settings(tmp_path))) as client:
        health = client.get("/api/health").json()
        assert health["tts_engine"] == "macos_say"
        assert "yt_dlp_available" in health

        res = client.post(
            "/api/shadowing/materials/text",
            json={"text": "Hello team.", "title": "Greeting"},
        )
        assert res.status_code == 202
        mat_id = res.json()["id"]

        mat = {}
        for _ in range(40):
            mat = client.get(f"/api/shadowing/materials/{mat_id}").json()
            if mat["status"] in ("ready", "failed"):
                break
            time.sleep(0.05)
        assert mat["status"] == "ready"
        mat_audio_path = Path(mat["audio_path"])
        assert mat_audio_path.is_file()

        patched = client.patch(
            f"/api/shadowing/materials/{mat_id}/sentences/0",
            json={"text": "Hello team"},
        )
        assert patched.status_code == 200
        assert patched.json()["sentences"][0]["text"] == "Hello team"

        att_res = client.post(
            f"/api/shadowing/materials/{mat_id}/attempts",
            files={"file": ("say.webm", b"0123456789abcdef", "audio/webm")},
            data={"sentence_index": "0", "feedback_language": "vi"},
        )
        assert att_res.status_code == 202
        att_id = att_res.json()["id"]

        att = {}
        for _ in range(40):
            att = client.get(f"/api/shadowing/attempts/{att_id}").json()
            if att["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert att["status"] == "completed"
        assert att["score_accuracy"] == 100
        assert att["score_overall"] == 92
        assert convert_kwargs and convert_kwargs[0].get("min_duration_sec") == 0.8

        att_audio_path = Path(att["audio_path"])
        assert att_audio_path.is_file()

        mat_list = client.get("/api/shadowing/materials").json()
        assert len(mat_list) == 1
        assert mat_list[0]["attempt_count"] == 1
        assert mat_list[0]["best_score"] == 92

        att_list = client.get(f"/api/shadowing/materials/{mat_id}/attempts").json()
        assert len(att_list) == 1
        assert att_list[0]["id"] == att_id

        mat_range = client.get(
            f"/api/shadowing/materials/{mat_id}/audio",
            headers={"Range": "bytes=0-3"},
        )
        assert mat_range.status_code == 206
        assert len(mat_range.content) == 4

        att_range = client.get(
            f"/api/shadowing/attempts/{att_id}/audio",
            headers={"Range": "bytes=0-3"},
        )
        assert att_range.status_code == 206
        assert len(att_range.content) == 4

        assert client.delete(f"/api/shadowing/materials/{mat_id}").status_code == 204
        assert client.get(f"/api/shadowing/materials/{mat_id}").status_code == 404
        assert client.get(f"/api/shadowing/attempts/{att_id}").status_code == 404
        assert not mat_audio_path.exists()
        assert not att_audio_path.exists()


def test_shadowing_youtube_validation_and_trim_flag(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, [], None))

    def fake_yt(url: str, dest_dir: Path, mid: str, start_sec: float = 0.0, end_sec=None):
        dest_dir.mkdir(parents=True, exist_ok=True)
        out = dest_dir / f"{mid}.wav"
        out.write_bytes(b"RIFF")
        return out, 180.0, True, "Sample Video"

    monkeypatch.setattr("app.worker.download_youtube_audio", fake_yt)
    monkeypatch.setattr(
        "app.worker.transcribe_audio",
        lambda wav, model: TranscriptResult(
            text="Hello.",
            words=[WordItem(index=0, word="Hello.", start=0.1, end=0.5, probability=0.9)],
        ),
    )

    with TestClient(create_app(_settings(tmp_path))) as client:
        assert (
            client.post(
                "/api/shadowing/materials/youtube",
                json={"url": "https://example.com/bad"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/shadowing/materials/youtube",
                json={"url": "https://youtu.be/abc123", "start_sec": 30, "end_sec": 10},
            ).status_code
            == 400
        )

        ok = client.post(
            "/api/shadowing/materials/youtube",
            json={"url": "https://youtu.be/abc123"},
        )
        assert ok.status_code == 202
        mid = ok.json()["id"]

        mat = {}
        for _ in range(40):
            mat = client.get(f"/api/shadowing/materials/{mid}").json()
            if mat["status"] in ("ready", "failed"):
                break
            time.sleep(0.05)

        assert mat["status"] == "ready"
        assert mat["was_trimmed"] is True
        assert mat["title"] == "Sample Video"
        assert len(mat["sentences"]) == 1


def test_shadowing_youtube_passes_configured_cookies_file(monkeypatch, tmp_path: Path):
    cookies = tmp_path / "yt_cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    seen_kwargs: list[dict] = []

    def fake_yt(url: str, dest_dir: Path, mid: str, start_sec: float = 0.0, end_sec=None, **kwargs):
        seen_kwargs.append(kwargs)
        dest_dir.mkdir(parents=True, exist_ok=True)
        out = dest_dir / f"{mid}.wav"
        out.write_bytes(b"RIFF")
        return out, 5.0, False, "Video"

    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, [], None))
    monkeypatch.setattr("app.worker.download_youtube_audio", fake_yt)
    monkeypatch.setattr(
        "app.worker.transcribe_audio",
        lambda wav, model: TranscriptResult(
            text="Hello.",
            words=[WordItem(index=0, word="Hello.", start=0.1, end=0.5, probability=0.9)],
        ),
    )

    cfg = _settings(tmp_path)
    cfg.ytdlp_cookies_file = cookies
    with TestClient(create_app(cfg)) as client:
        res = client.post("/api/shadowing/materials/youtube", json={"url": "https://youtu.be/abc123"})
        assert res.status_code == 202
        mid = res.json()["id"]
        mat = {}
        for _ in range(30):
            mat = client.get(f"/api/shadowing/materials/{mid}").json()
            if mat["status"] in ("ready", "failed"):
                break
            time.sleep(0.05)
        assert mat["status"] == "ready"
        assert seen_kwargs == [{"cookies_file": cookies}]


def test_shadowing_audio_upload_full_attempt_and_attempt_delete(
    monkeypatch, tmp_path: Path
):
    convert_calls: list[dict] = []

    def fake_convert(src: Path, dst: Path, **kw):
        convert_calls.append(kw)
        dst.write_bytes(b"RIFF")
        return 4.0

    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, ["qwen2.5:14b"], None))
    monkeypatch.setattr("app.worker.convert_to_wav_and_probe", fake_convert)
    monkeypatch.setattr(
        "app.worker.transcribe_audio",
        lambda wav, model: TranscriptResult(
            text="Keep practicing daily.",
            words=[
                WordItem(index=0, word="Keep", start=0.1, end=0.4, probability=0.95),
                WordItem(index=1, word="practicing", start=0.5, end=1.0, probability=0.92),
                WordItem(index=2, word="daily.", start=1.1, end=1.5, probability=0.94),
            ],
        ),
    )
    monkeypatch.setattr(
        "app.worker.evaluate_shadowing_attempt",
        lambda *a, **kw: ShadowingFeedback(
            pronunciation_score=90,
            rhythm_fluency_score=84,
            summary=ShadowingSummary(
                overall_comment="Great", strengths=["Steady"], improvements=[]
            ),
            pronunciation_tips=[],
            rhythm_feedback=ShadowingRhythmFeedback(
                pace_comparison="good", comment="Smooth", tips=[]
            ),
        ),
    )

    with TestClient(create_app(_settings(tmp_path))) as client:
        bad_ext = client.post(
            "/api/shadowing/materials/audio",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_ext.status_code == 400

        up = client.post(
            "/api/shadowing/materials/audio",
            files={"file": ("ref.mp3", b"0123456789abcdef", "audio/mpeg")},
            data={"title": "Daily Practice"},
        )
        assert up.status_code == 202
        mid = up.json()["id"]

        mat = {}
        for _ in range(40):
            mat = client.get(f"/api/shadowing/materials/{mid}").json()
            if mat["status"] in ("ready", "failed"):
                break
            time.sleep(0.05)
        assert mat["status"] == "ready"
        assert convert_calls[0]["min_duration_sec"] == 2.0
        assert convert_calls[0]["max_duration_sec"] == 300.0

        att_res = client.post(
            f"/api/shadowing/materials/{mid}/attempts",
            files={"file": ("full.webm", b"0123456789abcdef", "audio/webm")},
            data={"feedback_language": "en"},
        )
        assert att_res.status_code == 202
        att_id = att_res.json()["id"]

        att = {}
        for _ in range(40):
            att = client.get(f"/api/shadowing/attempts/{att_id}").json()
            if att["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert att["status"] == "completed"
        assert att["sentence_index"] is None
        assert att["reference_text"] == "Keep practicing daily."
        assert convert_calls[1]["min_duration_sec"] == 0.8

        att_file = Path(att["audio_path"])
        assert att_file.is_file()
        assert client.delete(f"/api/shadowing/attempts/{att_id}").status_code == 204
        assert not att_file.exists()
        assert client.get(f"/api/shadowing/attempts/{att_id}").status_code == 404
        assert client.get(f"/api/shadowing/materials/{mid}").status_code == 200


def test_shadowing_validation_errors_not_found_and_startup_recovery(
    monkeypatch, tmp_path: Path
):
    settings = _settings(tmp_path)
    settings.ensure_dirs()
    repo = ShadowingRepository(settings.db_path)
    repo.init_db()

    mat_wav = settings.shadowing_materials_dir / "stale-mat.wav"
    mat_wav.write_bytes(b"RIFF")
    repo.create_material(
        material_id="stale-mat",
        title="Interrupted Material",
        source_type=ShadowingSourceType.text,
        source_url=None,
        voice_id="af_heart",
        audio_path=str(mat_wav),
    )
    repo.update_material_status("stale-mat", ShadowingMaterialStatus.synthesizing)

    ready_wav = settings.shadowing_materials_dir / "ready-mat.wav"
    ready_wav.write_bytes(b"RIFF")
    repo.create_material(
        material_id="ready-mat",
        title="Ready Material",
        source_type=ShadowingSourceType.text,
        source_url=None,
        voice_id="af_heart",
        audio_path=str(ready_wav),
    )
    repo.save_material_ready(
        material_id="ready-mat",
        duration_sec=2.0,
        ref_wpm=120.0,
        was_trimmed=False,
        full_text="Hello world.",
        sentences=[ShadowingSentence(index=0, text="Hello world.", start=0.0, end=2.0)],
    )

    att_webm = settings.shadowing_attempts_dir / "stale-att.webm"
    att_webm.write_bytes(b"webm")
    repo.create_attempt(
        attempt_id="stale-att",
        material_id="ready-mat",
        sentence_index=0,
        reference_text="Hello world.",
        ref_duration_sec=2.0,
        ref_wpm=120.0,
        audio_path=str(att_webm),
        feedback_language=FeedbackLanguage.vi,
        llm_model=settings.default_llm_model,
    )
    repo.update_attempt_status("stale-att", ShadowingAttemptStatus.evaluating)

    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, [], None))
    with TestClient(create_app(settings)) as client:
        stale_mat = client.get("/api/shadowing/materials/stale-mat").json()
        assert stale_mat["status"] == "failed"
        assert stale_mat["error_message"]

        stale_att = client.get("/api/shadowing/attempts/stale-att").json()
        assert stale_att["status"] == "failed"
        assert stale_att["error_message"]

        # Attempts on failed/non-ready material are rejected
        not_ready = client.post(
            "/api/shadowing/materials/stale-mat/attempts",
            files={"file": ("a.webm", b"1234", "audio/webm")},
        )
        assert not_ready.status_code == 409

        # Text validation & voice validation
        assert (
            client.post("/api/shadowing/materials/text", json={"text": "   "}).status_code
            == 400
        )
        assert (
            client.post(
                "/api/shadowing/materials/text",
                json={"text": " ".join(["word"] * 601)},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/shadowing/materials/text",
                json={"text": "Hello.", "voice_id": "invalid_voice"},
            ).status_code
            == 400
        )

        # Sentence patch validation & 404
        assert (
            client.patch(
                "/api/shadowing/materials/ready-mat/sentences/0",
                json={"text": "   "},
            ).status_code
            == 400
        )
        assert (
            client.patch(
                "/api/shadowing/materials/ready-mat/sentences/99",
                json={"text": "Valid"},
            ).status_code
            == 404
        )

        # Missing resources return 404
        assert client.get("/api/shadowing/materials/missing").status_code == 404
        assert client.get("/api/shadowing/materials/missing/audio").status_code == 404
        assert client.delete("/api/shadowing/materials/missing").status_code == 404
        assert client.get("/api/shadowing/materials/missing/attempts").status_code == 404
        assert client.get("/api/shadowing/attempts/missing").status_code == 404
        assert client.get("/api/shadowing/attempts/missing/audio").status_code == 404
        assert client.delete("/api/shadowing/attempts/missing").status_code == 404
