from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Iterator
from app.models import (
    AcousticMetrics,
    EvaluationFeedback,
    EvaluationListItem,
    EvaluationRecord,
    EvaluationStatus,
    FeedbackLanguage,
    WordItem,
)

STALE_STATUSES = (
    EvaluationStatus.queued.value,
    EvaluationStatus.converting.value,
    EvaluationStatus.transcribing.value,
    EvaluationStatus.evaluating.value,
)


class EvaluationRepository:
    """SQLite persistence repository for speech evaluation records."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create the evaluations table and indexes if they do not exist."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS evaluations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    audio_filename TEXT NOT NULL,
                    audio_path TEXT NOT NULL,
                    duration_sec REAL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    feedback_language TEXT NOT NULL,
                    whisper_model TEXT NOT NULL,
                    llm_model TEXT NOT NULL,
                    transcript_text TEXT,
                    words_json TEXT,
                    metrics_json TEXT,
                    evaluation_json TEXT,
                    score_overall INTEGER,
                    score_pronunciation INTEGER,
                    score_grammar INTEGER,
                    score_vocabulary INTEGER,
                    score_fluency INTEGER,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_evaluations_created_at ON evaluations (created_at DESC)"
            )

    def create(
        self,
        eval_id: str,
        title: str,
        audio_filename: str,
        audio_path: str,
        feedback_language: FeedbackLanguage,
        whisper_model: str,
        llm_model: str,
    ) -> EvaluationRecord:
        """Insert a new queued evaluation record and return it."""
        created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO evaluations (
                    id, title, audio_filename, audio_path, status,
                    feedback_language, whisper_model, llm_model, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    title,
                    audio_filename,
                    audio_path,
                    EvaluationStatus.queued.value,
                    feedback_language.value,
                    whisper_model,
                    llm_model,
                    created_at,
                ),
            )
        record = self.get(eval_id)
        assert record is not None
        return record

    def get(self, eval_id: str) -> EvaluationRecord | None:
        """Fetch a full evaluation record by ID, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM evaluations WHERE id = ?", (eval_id,)
            ).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def list_all(self, q: str | None = None) -> list[EvaluationListItem]:
        """List evaluations sorted newest first, optionally filtered by title or transcript."""
        query = q.strip().lower() if q else ""
        with self._connect() as conn:
            if query:
                pattern = f"%{query}%"
                rows = conn.execute(
                    """
                    SELECT id, title, audio_filename, duration_sec, status,
                           feedback_language, llm_model, score_overall,
                           score_pronunciation, score_grammar, score_vocabulary,
                           score_fluency, created_at
                    FROM evaluations
                    WHERE LOWER(title) LIKE ? OR LOWER(COALESCE(transcript_text, '')) LIKE ?
                    ORDER BY created_at DESC
                    """,
                    (pattern, pattern),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, title, audio_filename, duration_sec, status,
                           feedback_language, llm_model, score_overall,
                           score_pronunciation, score_grammar, score_vocabulary,
                           score_fluency, created_at
                    FROM evaluations
                    ORDER BY created_at DESC
                    """
                ).fetchall()
        return [self._row_to_list_item(row) for row in rows]

    def update_status(
        self,
        eval_id: str,
        status: EvaluationStatus,
        error_message: str | None = None,
    ) -> None:
        """Update job status and optional error message."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE evaluations SET status = ?, error_message = ? WHERE id = ?",
                (status.value, error_message, eval_id),
            )

    def save_transcription(
        self,
        eval_id: str,
        duration_sec: float,
        transcript_text: str,
        words: list[WordItem],
        metrics: AcousticMetrics,
    ) -> None:
        """Persist Whisper transcript, word timestamps, and deterministic metrics."""
        words_json = json.dumps([w.model_dump() for w in words])
        metrics_json = metrics.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE evaluations
                SET duration_sec = ?, transcript_text = ?, words_json = ?, metrics_json = ?
                WHERE id = ?
                """,
                (duration_sec, transcript_text, words_json, metrics_json, eval_id),
            )

    def save_evaluation(
        self,
        eval_id: str,
        feedback: EvaluationFeedback,
        score_overall: int,
        feedback_language: FeedbackLanguage | None = None,
        llm_model: str | None = None,
    ) -> None:
        """Persist LLM evaluation feedback, component scores, and mark job completed."""
        evaluation_json = feedback.model_dump_json()
        scores = feedback.scores
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE evaluations
                SET status = ?,
                    error_message = NULL,
                    evaluation_json = ?,
                    score_overall = ?,
                    score_pronunciation = ?,
                    score_grammar = ?,
                    score_vocabulary = ?,
                    score_fluency = ?,
                    feedback_language = COALESCE(?, feedback_language),
                    llm_model = COALESCE(?, llm_model)
                WHERE id = ?
                """,
                (
                    EvaluationStatus.completed.value,
                    evaluation_json,
                    score_overall,
                    scores.pronunciation,
                    scores.grammar,
                    scores.vocabulary,
                    scores.fluency,
                    feedback_language.value if feedback_language is not None else None,
                    llm_model,
                    eval_id,
                ),
            )

    def mark_stale_jobs_failed(self) -> int:
        """Mark interrupted in-flight jobs as failed on server startup."""
        placeholders = ", ".join("?" for _ in STALE_STATUSES)
        message = "Quá trình xử lý bị gián đoạn do server khởi động lại. Vui lòng thử lại."
        with self._connect() as conn:
            cursor = conn.execute(
                f"""
                UPDATE evaluations
                SET status = ?, error_message = ?
                WHERE status IN ({placeholders})
                """,
                (EvaluationStatus.failed.value, message, *STALE_STATUSES),
            )
            return cursor.rowcount

    def delete(self, eval_id: str) -> EvaluationRecord | None:
        """Delete an evaluation record and return the deleted record if it existed."""
        record = self.get(eval_id)
        if record is None:
            return None
        with self._connect() as conn:
            conn.execute("DELETE FROM evaluations WHERE id = ?", (eval_id,))
        return record

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> EvaluationRecord:
        words_raw = json.loads(row["words_json"]) if row["words_json"] else None
        words = [WordItem.model_validate(item) for item in words_raw] if words_raw is not None else None
        metrics = (
            AcousticMetrics.model_validate_json(row["metrics_json"])
            if row["metrics_json"]
            else None
        )
        evaluation = (
            EvaluationFeedback.model_validate_json(row["evaluation_json"])
            if row["evaluation_json"]
            else None
        )
        return EvaluationRecord(
            id=row["id"],
            title=row["title"],
            audio_filename=row["audio_filename"],
            audio_path=row["audio_path"],
            duration_sec=row["duration_sec"],
            status=EvaluationStatus(row["status"]),
            error_message=row["error_message"],
            feedback_language=FeedbackLanguage(row["feedback_language"]),
            whisper_model=row["whisper_model"],
            llm_model=row["llm_model"],
            transcript_text=row["transcript_text"],
            words=words,
            metrics=metrics,
            evaluation=evaluation,
            score_overall=row["score_overall"],
            score_pronunciation=row["score_pronunciation"],
            score_grammar=row["score_grammar"],
            score_vocabulary=row["score_vocabulary"],
            score_fluency=row["score_fluency"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_list_item(row: sqlite3.Row) -> EvaluationListItem:
        return EvaluationListItem(
            id=row["id"],
            title=row["title"],
            audio_filename=row["audio_filename"],
            duration_sec=row["duration_sec"],
            status=EvaluationStatus(row["status"]),
            feedback_language=FeedbackLanguage(row["feedback_language"]),
            llm_model=row["llm_model"],
            score_overall=row["score_overall"],
            score_pronunciation=row["score_pronunciation"],
            score_grammar=row["score_grammar"],
            score_vocabulary=row["score_vocabulary"],
            score_fluency=row["score_fluency"],
            created_at=row["created_at"],
        )
