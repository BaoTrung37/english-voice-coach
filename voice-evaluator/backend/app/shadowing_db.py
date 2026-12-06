from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Iterator

from app.models import AcousticMetrics, FeedbackLanguage, WordItem
from app.shadowing_models import (
    ShadowingAttemptListItem,
    ShadowingAttemptRecord,
    ShadowingAttemptStatus,
    ShadowingFeedback,
    ShadowingMaterialListItem,
    ShadowingMaterialRecord,
    ShadowingMaterialStatus,
    ShadowingSentence,
    ShadowingSourceType,
    WordDiffItem,
)

STALE_MATERIAL_STATUSES = (
    ShadowingMaterialStatus.queued.value,
    ShadowingMaterialStatus.downloading.value,
    ShadowingMaterialStatus.synthesizing.value,
    ShadowingMaterialStatus.converting.value,
    ShadowingMaterialStatus.transcribing.value,
)

STALE_ATTEMPT_STATUSES = (
    ShadowingAttemptStatus.queued.value,
    ShadowingAttemptStatus.converting.value,
    ShadowingAttemptStatus.transcribing.value,
    ShadowingAttemptStatus.evaluating.value,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ShadowingRepository:
    """SQLite persistence repository for shadowing materials and practice attempts."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        # Enforce foreign key constraints per connection so ON DELETE CASCADE works reliably.
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create shadowing_materials and shadowing_attempts tables and indexes."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shadowing_materials (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_url TEXT,
                    voice_id TEXT,
                    audio_path TEXT NOT NULL,
                    duration_sec REAL,
                    ref_wpm REAL,
                    was_trimmed INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    full_text TEXT,
                    sentences_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shadowing_attempts (
                    id TEXT PRIMARY KEY,
                    material_id TEXT NOT NULL REFERENCES shadowing_materials(id) ON DELETE CASCADE,
                    sentence_index INTEGER,
                    reference_text TEXT NOT NULL,
                    ref_duration_sec REAL,
                    ref_wpm REAL,
                    audio_path TEXT NOT NULL,
                    duration_sec REAL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    feedback_language TEXT NOT NULL,
                    llm_model TEXT NOT NULL,
                    spoken_text TEXT,
                    words_json TEXT,
                    word_diff_json TEXT,
                    metrics_json TEXT,
                    feedback_json TEXT,
                    score_overall INTEGER,
                    score_accuracy INTEGER,
                    score_pronunciation INTEGER,
                    score_rhythm_fluency INTEGER,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_shadowing_materials_created_at "
                "ON shadowing_materials (created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_shadowing_attempts_material_created "
                "ON shadowing_attempts (material_id, created_at DESC)"
            )

    def create_material(
        self,
        material_id: str,
        title: str,
        source_type: ShadowingSourceType,
        source_url: str | None,
        voice_id: str | None,
        audio_path: str,
        was_trimmed: bool = False,
    ) -> ShadowingMaterialRecord:
        """Insert a new queued shadowing material and return it."""
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO shadowing_materials (
                    id, title, source_type, source_url, voice_id,
                    audio_path, was_trimmed, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    material_id,
                    title,
                    source_type.value,
                    source_url,
                    voice_id,
                    audio_path,
                    1 if was_trimmed else 0,
                    ShadowingMaterialStatus.queued.value,
                    created_at,
                ),
            )
        record = self.get_material(material_id)
        assert record is not None
        return record

    def get_material(self, material_id: str) -> ShadowingMaterialRecord | None:
        """Fetch a full shadowing material record by ID, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM shadowing_materials WHERE id = ?", (material_id,)
            ).fetchone()
        if row is None:
            return None
        return self._row_to_material(row)

    def list_materials(self) -> list[ShadowingMaterialListItem]:
        """List shadowing materials sorted newest first with attempt count and best score."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    m.id,
                    m.title,
                    m.source_type,
                    m.source_url,
                    m.voice_id,
                    m.duration_sec,
                    m.ref_wpm,
                    m.was_trimmed,
                    m.status,
                    m.error_message,
                    m.sentences_json,
                    m.created_at,
                    COUNT(a.id) AS attempt_count,
                    MAX(a.score_overall) AS best_score
                FROM shadowing_materials m
                LEFT JOIN shadowing_attempts a ON a.material_id = m.id
                GROUP BY m.id
                ORDER BY m.created_at DESC
                """
            ).fetchall()
        return [self._row_to_material_list_item(row) for row in rows]

    def update_material_status(
        self,
        material_id: str,
        status: ShadowingMaterialStatus,
        error_message: str | None = None,
        title: str | None = None,
    ) -> None:
        """Update material processing status, optional error message, and optional title."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE shadowing_materials
                SET status = ?, error_message = ?, title = COALESCE(?, title)
                WHERE id = ?
                """,
                (status.value, error_message, title, material_id),
            )

    def save_material_ready(
        self,
        material_id: str,
        duration_sec: float,
        ref_wpm: float,
        was_trimmed: bool,
        full_text: str,
        sentences: list[ShadowingSentence],
        title: str | None = None,
        audio_path: str | None = None,
    ) -> None:
        """Persist segmented sentences and mark the material ready for practice."""
        sentences_json = json.dumps([s.model_dump() for s in sentences])
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE shadowing_materials
                SET status = ?,
                    error_message = NULL,
                    duration_sec = ?,
                    ref_wpm = ?,
                    was_trimmed = ?,
                    full_text = ?,
                    sentences_json = ?,
                    title = COALESCE(?, title),
                    audio_path = COALESCE(?, audio_path)
                WHERE id = ?
                """,
                (
                    ShadowingMaterialStatus.ready.value,
                    duration_sec,
                    ref_wpm,
                    1 if was_trimmed else 0,
                    full_text,
                    sentences_json,
                    title,
                    audio_path,
                    material_id,
                ),
            )

    def update_sentence_text(
        self,
        material_id: str,
        sentence_index: int,
        new_text: str,
    ) -> ShadowingMaterialRecord | None:
        """Update a single sentence's text while keeping its start/end timestamps intact."""
        material = self.get_material(material_id)
        if material is None:
            return None

        cleaned = new_text.strip()
        if not cleaned:
            raise ValueError("Sentence text cannot be empty")

        updated_sentences: list[ShadowingSentence] = []
        found = False
        for sentence in material.sentences:
            if sentence.index == sentence_index:
                updated_sentences.append(sentence.model_copy(update={"text": cleaned}))
                found = True
            else:
                updated_sentences.append(sentence)

        if not found:
            raise ValueError(f"Sentence index {sentence_index} not found")

        full_text = " ".join(s.text for s in updated_sentences)
        sentences_json = json.dumps([s.model_dump() for s in updated_sentences])
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE shadowing_materials
                SET full_text = ?, sentences_json = ?
                WHERE id = ?
                """,
                (full_text, sentences_json, material_id),
            )
        return self.get_material(material_id)

    def delete_material(self, material_id: str) -> list[str]:
        """Delete a material and cascade-delete its attempts, returning audio paths to unlink."""
        with self._connect() as conn:
            mat_row = conn.execute(
                "SELECT audio_path FROM shadowing_materials WHERE id = ?",
                (material_id,),
            ).fetchone()
            if mat_row is None:
                return []

            att_rows = conn.execute(
                "SELECT audio_path FROM shadowing_attempts WHERE material_id = ?",
                (material_id,),
            ).fetchall()

            paths = [mat_row["audio_path"], *(row["audio_path"] for row in att_rows)]
            conn.execute("DELETE FROM shadowing_materials WHERE id = ?", (material_id,))
        return [p for p in dict.fromkeys(paths) if p]

    def create_attempt(
        self,
        attempt_id: str,
        material_id: str,
        sentence_index: int | None,
        reference_text: str,
        ref_duration_sec: float | None,
        ref_wpm: float | None,
        audio_path: str,
        feedback_language: FeedbackLanguage,
        llm_model: str,
    ) -> ShadowingAttemptRecord:
        """Insert a new queued shadowing attempt and return it."""
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO shadowing_attempts (
                    id, material_id, sentence_index, reference_text,
                    ref_duration_sec, ref_wpm, audio_path, status,
                    feedback_language, llm_model, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    material_id,
                    sentence_index,
                    reference_text,
                    ref_duration_sec,
                    ref_wpm,
                    audio_path,
                    ShadowingAttemptStatus.queued.value,
                    feedback_language.value,
                    llm_model,
                    created_at,
                ),
            )
        record = self.get_attempt(attempt_id)
        assert record is not None
        return record

    def get_attempt(self, attempt_id: str) -> ShadowingAttemptRecord | None:
        """Fetch a full shadowing attempt record by ID, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM shadowing_attempts WHERE id = ?", (attempt_id,)
            ).fetchone()
        if row is None:
            return None
        return self._row_to_attempt(row)

    def list_attempts(self, material_id: str) -> list[ShadowingAttemptListItem]:
        """List attempts for a given material sorted newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    id, material_id, sentence_index, reference_text, duration_sec,
                    status, error_message, feedback_language, llm_model,
                    score_overall, score_accuracy, score_pronunciation,
                    score_rhythm_fluency, created_at
                FROM shadowing_attempts
                WHERE material_id = ?
                ORDER BY created_at DESC
                """,
                (material_id,),
            ).fetchall()
        return [self._row_to_attempt_list_item(row) for row in rows]

    def update_attempt_status(
        self,
        attempt_id: str,
        status: ShadowingAttemptStatus,
        error_message: str | None = None,
    ) -> None:
        """Update attempt status and optional error message."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE shadowing_attempts SET status = ?, error_message = ? WHERE id = ?",
                (status.value, error_message, attempt_id),
            )

    def save_attempt_transcription(
        self,
        attempt_id: str,
        duration_sec: float,
        spoken_text: str,
        words: list[WordItem],
        word_diff: list[WordDiffItem],
        metrics: AcousticMetrics,
    ) -> None:
        """Persist Whisper transcript, deterministic word diff, and acoustic metrics."""
        words_json = json.dumps([w.model_dump() for w in words])
        word_diff_json = json.dumps([d.model_dump() for d in word_diff])
        metrics_json = metrics.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE shadowing_attempts
                SET duration_sec = ?,
                    spoken_text = ?,
                    words_json = ?,
                    word_diff_json = ?,
                    metrics_json = ?
                WHERE id = ?
                """,
                (
                    duration_sec,
                    spoken_text,
                    words_json,
                    word_diff_json,
                    metrics_json,
                    attempt_id,
                ),
            )

    def save_attempt_evaluation(
        self,
        attempt_id: str,
        feedback: ShadowingFeedback,
        score_overall: int,
        score_accuracy: int,
    ) -> None:
        """Persist LLM feedback, component scores, and mark the attempt completed."""
        feedback_json = feedback.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE shadowing_attempts
                SET status = ?,
                    error_message = NULL,
                    feedback_json = ?,
                    score_overall = ?,
                    score_accuracy = ?,
                    score_pronunciation = ?,
                    score_rhythm_fluency = ?
                WHERE id = ?
                """,
                (
                    ShadowingAttemptStatus.completed.value,
                    feedback_json,
                    score_overall,
                    score_accuracy,
                    feedback.pronunciation_score,
                    feedback.rhythm_fluency_score,
                    attempt_id,
                ),
            )

    def delete_attempt(self, attempt_id: str) -> str | None:
        """Delete a single attempt and return its audio path, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT audio_path FROM shadowing_attempts WHERE id = ?",
                (attempt_id,),
            ).fetchone()
            if row is None:
                return None
            conn.execute("DELETE FROM shadowing_attempts WHERE id = ?", (attempt_id,))
            return row["audio_path"]

    def mark_stale_jobs_failed(self) -> int:
        """Mark interrupted in-flight material and attempt jobs as failed on startup."""
        message = "Quá trình xử lý bị gián đoạn do server khởi động lại. Vui lòng thử lại."
        mat_placeholders = ", ".join("?" for _ in STALE_MATERIAL_STATUSES)
        att_placeholders = ", ".join("?" for _ in STALE_ATTEMPT_STATUSES)
        with self._connect() as conn:
            mat_cursor = conn.execute(
                f"""
                UPDATE shadowing_materials
                SET status = ?, error_message = ?
                WHERE status IN ({mat_placeholders})
                """,
                (ShadowingMaterialStatus.failed.value, message, *STALE_MATERIAL_STATUSES),
            )
            att_cursor = conn.execute(
                f"""
                UPDATE shadowing_attempts
                SET status = ?, error_message = ?
                WHERE status IN ({att_placeholders})
                """,
                (ShadowingAttemptStatus.failed.value, message, *STALE_ATTEMPT_STATUSES),
            )
            return mat_cursor.rowcount + att_cursor.rowcount

    def _row_to_material(self, row: sqlite3.Row) -> ShadowingMaterialRecord:
        sentences = (
            [ShadowingSentence.model_validate(item) for item in json.loads(row["sentences_json"])]
            if row["sentences_json"]
            else []
        )
        return ShadowingMaterialRecord(
            id=row["id"],
            title=row["title"],
            source_type=ShadowingSourceType(row["source_type"]),
            source_url=row["source_url"],
            voice_id=row["voice_id"],
            audio_path=row["audio_path"],
            duration_sec=row["duration_sec"],
            ref_wpm=row["ref_wpm"],
            was_trimmed=bool(row["was_trimmed"]),
            status=ShadowingMaterialStatus(row["status"]),
            error_message=row["error_message"],
            full_text=row["full_text"],
            sentences=sentences,
            created_at=row["created_at"],
        )

    def _row_to_material_list_item(self, row: sqlite3.Row) -> ShadowingMaterialListItem:
        sentence_count = len(json.loads(row["sentences_json"])) if row["sentences_json"] else 0
        return ShadowingMaterialListItem(
            id=row["id"],
            title=row["title"],
            source_type=ShadowingSourceType(row["source_type"]),
            source_url=row["source_url"],
            voice_id=row["voice_id"],
            duration_sec=row["duration_sec"],
            ref_wpm=row["ref_wpm"],
            was_trimmed=bool(row["was_trimmed"]),
            status=ShadowingMaterialStatus(row["status"]),
            error_message=row["error_message"],
            sentence_count=sentence_count,
            attempt_count=row["attempt_count"] or 0,
            best_score=row["best_score"],
            created_at=row["created_at"],
        )

    def _row_to_attempt(self, row: sqlite3.Row) -> ShadowingAttemptRecord:
        words = (
            [WordItem.model_validate(w) for w in json.loads(row["words_json"])]
            if row["words_json"]
            else None
        )
        word_diff = (
            [WordDiffItem.model_validate(d) for d in json.loads(row["word_diff_json"])]
            if row["word_diff_json"]
            else None
        )
        metrics = (
            AcousticMetrics.model_validate_json(row["metrics_json"])
            if row["metrics_json"]
            else None
        )
        feedback = (
            ShadowingFeedback.model_validate_json(row["feedback_json"])
            if row["feedback_json"]
            else None
        )
        return ShadowingAttemptRecord(
            id=row["id"],
            material_id=row["material_id"],
            sentence_index=row["sentence_index"],
            reference_text=row["reference_text"],
            ref_duration_sec=row["ref_duration_sec"],
            ref_wpm=row["ref_wpm"],
            audio_path=row["audio_path"],
            duration_sec=row["duration_sec"],
            status=ShadowingAttemptStatus(row["status"]),
            error_message=row["error_message"],
            feedback_language=FeedbackLanguage(row["feedback_language"]),
            llm_model=row["llm_model"],
            spoken_text=row["spoken_text"],
            words=words,
            word_diff=word_diff,
            metrics=metrics,
            feedback=feedback,
            score_overall=row["score_overall"],
            score_accuracy=row["score_accuracy"],
            score_pronunciation=row["score_pronunciation"],
            score_rhythm_fluency=row["score_rhythm_fluency"],
            created_at=row["created_at"],
        )

    def _row_to_attempt_list_item(self, row: sqlite3.Row) -> ShadowingAttemptListItem:
        return ShadowingAttemptListItem(
            id=row["id"],
            material_id=row["material_id"],
            sentence_index=row["sentence_index"],
            reference_text=row["reference_text"],
            duration_sec=row["duration_sec"],
            status=ShadowingAttemptStatus(row["status"]),
            error_message=row["error_message"],
            feedback_language=FeedbackLanguage(row["feedback_language"]),
            llm_model=row["llm_model"],
            score_overall=row["score_overall"],
            score_accuracy=row["score_accuracy"],
            score_pronunciation=row["score_pronunciation"],
            score_rhythm_fluency=row["score_rhythm_fluency"],
            created_at=row["created_at"],
        )
