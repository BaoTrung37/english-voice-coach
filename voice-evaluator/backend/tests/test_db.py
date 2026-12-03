from pathlib import Path
from app.db import EvaluationRepository
from app.models import (
    AcousticMetrics,
    EvaluationFeedback,
    EvaluationStatus,
    EvaluationSummary,
    FeedbackLanguage,
    ScoreBreakdown,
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
        summary=EvaluationSummary(
            overall_comment="Good",
            strengths=["Clear"],
            improvements=["Pacing"],
        ),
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
    assert fetched.score_pronunciation == 74
    assert fetched.score_grammar == 76
    assert fetched.score_vocabulary == 80
    assert fetched.score_fluency == 75
    assert fetched.words is not None and len(fetched.words) == 1
    assert fetched.metrics is not None and fetched.metrics.wpm == 120.0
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
        repo.update_status(
            eid,
            status,
            error_message="old err" if status == EvaluationStatus.failed else None,
        )

    changed = repo.mark_stale_jobs_failed()
    assert changed == 4
    for eid in ("q1", "c1", "t1", "e1"):
        rec = repo.get(eid)
        assert rec is not None and rec.status == EvaluationStatus.failed
        assert rec.error_message is not None and len(rec.error_message) > 0
    assert repo.get("done").status == EvaluationStatus.completed
    assert repo.get("err").error_message == "old err"
