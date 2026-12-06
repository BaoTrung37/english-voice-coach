import sqlite3
from pathlib import Path
import pytest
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
    assert mat.was_trimmed is False

    sentences = [
        ShadowingSentence(
            index=0,
            text="Hello team.",
            start=0.0,
            end=1.2,
            words=[
                WordItem(index=0, word="Hello", start=0.0, end=0.5, probability=0.95),
                WordItem(index=1, word="team.", start=0.6, end=1.2, probability=0.92),
            ],
        )
    ]
    repo.save_material_ready(
        "mat-1",
        duration_sec=1.2,
        ref_wpm=100.0,
        was_trimmed=True,
        full_text="Hello team.",
        sentences=sentences,
    )
    ready_mat = repo.get_material("mat-1")
    assert ready_mat is not None
    assert ready_mat.status == ShadowingMaterialStatus.ready
    assert ready_mat.was_trimmed is True
    assert len(ready_mat.sentences) == 1

    updated = repo.update_sentence_text("mat-1", 0, "Hello dev team.")
    assert updated is not None and updated.sentences[0].text == "Hello dev team."
    assert updated.sentences[0].start == 0.0 and updated.sentences[0].end == 1.2
    assert updated.full_text == "Hello dev team."

    assert repo.update_sentence_text("missing-mat", 0, "Text") is None
    with pytest.raises(ValueError):
        repo.update_sentence_text("mat-1", 99, "Out of range")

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
    assert att.status == ShadowingAttemptStatus.queued

    repo.save_attempt_transcription(
        "att-1",
        duration_sec=1.1,
        spoken_text="Hello dev team",
        words=[],
        word_diff=[WordDiffItem(ref_word="Hello", spoken_word="Hello", status="correct")],
        metrics=AcousticMetrics(
            wpm=110.0,
            pause_count=0,
            long_pauses=[],
            speech_ratio=0.9,
            filler_words={},
            avg_word_confidence=0.95,
            low_confidence_words=[],
        ),
    )
    fb = ShadowingFeedback(
        pronunciation_score=85,
        rhythm_fluency_score=88,
        summary=ShadowingSummary(overall_comment="Tốt", strengths=["Rõ"], improvements=[]),
        pronunciation_tips=[],
        rhythm_feedback=ShadowingRhythmFeedback(pace_comparison="good", comment="Ổn", tips=[]),
    )
    repo.save_attempt_evaluation("att-1", fb, score_overall=89, score_accuracy=95)

    fetched_att = repo.get_attempt("att-1")
    assert fetched_att is not None
    assert fetched_att.status == ShadowingAttemptStatus.completed
    assert fetched_att.score_overall == 89
    assert fetched_att.score_accuracy == 95
    assert fetched_att.score_pronunciation == 85
    assert fetched_att.score_rhythm_fluency == 88

    attempts = repo.list_attempts("mat-1")
    assert len(attempts) == 1 and attempts[0].id == "att-1"

    items = repo.list_materials()
    assert len(items) == 1 and items[0].attempt_count == 1 and items[0].best_score == 89

    # Create a second attempt and verify delete_attempt removes only it
    repo.create_attempt(
        attempt_id="att-2",
        material_id="mat-1",
        sentence_index=None,
        reference_text="Hello dev team.",
        ref_duration_sec=1.2,
        ref_wpm=100.0,
        audio_path=str(tmp_path / "att-2.webm"),
        feedback_language=FeedbackLanguage.en,
        llm_model="qwen2.5:14b",
    )
    assert repo.delete_attempt("att-2") == str(tmp_path / "att-2.webm")
    assert repo.delete_attempt("att-2") is None
    assert repo.get_attempt("att-2") is None

    paths_to_remove = repo.delete_material("mat-1")
    assert set(paths_to_remove) == {str(tmp_path / "mat-1.wav"), str(tmp_path / "att-1.webm")}
    assert repo.delete_material("mat-1") == []
    assert repo.get_material("mat-1") is None
    assert repo.get_attempt("att-1") is None


def test_foreign_key_constraint_enabled_and_mark_stale_shadowing_jobs_failed(tmp_path: Path):
    repo = ShadowingRepository(tmp_path / "app.db")
    repo.init_db()

    # Creating attempt for non-existent material fails due to PRAGMA foreign_keys = ON
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_attempt(
            attempt_id="orphan",
            material_id="nonexistent",
            sentence_index=None,
            reference_text="Hi",
            ref_duration_sec=1.0,
            ref_wpm=100.0,
            audio_path=str(tmp_path / "orphan.wav"),
            feedback_language=FeedbackLanguage.vi,
            llm_model="qwen2.5:14b",
        )

    for mid, st in [
        ("mq", ShadowingMaterialStatus.queued),
        ("md", ShadowingMaterialStatus.downloading),
        ("ms", ShadowingMaterialStatus.synthesizing),
        ("mc", ShadowingMaterialStatus.converting),
        ("mt", ShadowingMaterialStatus.transcribing),
        ("mr", ShadowingMaterialStatus.ready),
        ("mf", ShadowingMaterialStatus.failed),
    ]:
        repo.create_material(mid, mid, ShadowingSourceType.text, None, "af_heart", str(tmp_path / f"{mid}.wav"))
        repo.update_material_status(
            mid,
            st,
            error_message="prior error" if st == ShadowingMaterialStatus.failed else None,
        )

    for aid, st in [
        ("aq", ShadowingAttemptStatus.queued),
        ("ac", ShadowingAttemptStatus.converting),
        ("at", ShadowingAttemptStatus.transcribing),
        ("ae", ShadowingAttemptStatus.evaluating),
        ("ad", ShadowingAttemptStatus.completed),
        ("af", ShadowingAttemptStatus.failed),
    ]:
        repo.create_attempt(aid, "mr", None, "Hi", 1.0, 100.0, str(tmp_path / f"{aid}.wav"), FeedbackLanguage.vi, "qwen2.5:14b")
        repo.update_attempt_status(
            aid,
            st,
            error_message="prior attempt err" if st == ShadowingAttemptStatus.failed else None,
        )

    changed = repo.mark_stale_jobs_failed()
    assert changed == 9  # 5 stale materials + 4 stale attempts

    for mid in ("mq", "md", "ms", "mc", "mt"):
        rec = repo.get_material(mid)
        assert rec is not None and rec.status == ShadowingMaterialStatus.failed
        assert rec.error_message
    assert repo.get_material("mr").status == ShadowingMaterialStatus.ready
    assert repo.get_material("mf").error_message == "prior error"

    for aid in ("aq", "ac", "at", "ae"):
        rec = repo.get_attempt(aid)
        assert rec is not None and rec.status == ShadowingAttemptStatus.failed
        assert rec.error_message
    assert repo.get_attempt("ad").status == ShadowingAttemptStatus.completed
    assert repo.get_attempt("af").error_message == "prior attempt err"
