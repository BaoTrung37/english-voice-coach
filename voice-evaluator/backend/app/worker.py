import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
import tempfile

from app.config import Settings
from app.db import EvaluationRepository
from app.models import (
    AcousticMetrics,
    EvaluationStatus,
    FeedbackLanguage,
    WordItem,
)
from app.services.audio import AudioValidationError, convert_to_wav_and_probe
from app.services.matcher import attach_issue_timestamps
from app.services.metrics import compute_metrics
from app.services.ollama_service import (
    OllamaResponseError,
    OllamaUnavailableError,
    compute_overall_score,
    evaluate_speech,
)
from app.services.whisper_service import EmptyTranscriptError, transcribe_audio

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _FullJob:
    eval_id: str


@dataclass(frozen=True)
class _ReEvaluateJob:
    eval_id: str
    feedback_language: FeedbackLanguage
    llm_model: str


_QueueItem = _FullJob | _ReEvaluateJob | None


class EvaluationWorker:
    """Sequential asyncio background worker executing the 3-step evaluation pipeline."""

    def __init__(self, repo: EvaluationRepository, settings: Settings) -> None:
        self.repo = repo
        self.settings = settings
        self._queue: asyncio.Queue[_QueueItem] | None = None
        self._task: asyncio.Task[None] | None = None

    def _ensure_queue(self) -> asyncio.Queue[_QueueItem]:
        if self._queue is None:
            self._queue = asyncio.Queue()
        return self._queue

    async def start(self) -> None:
        """Start the background worker loop if not already running."""
        self._ensure_queue()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        """Gracefully stop the background worker loop."""
        if self._task is None:
            return
        queue = self._ensure_queue()
        await queue.put(None)
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        finally:
            self._task = None
            self._queue = None

    async def enqueue_full(self, eval_id: str) -> None:
        """Enqueue a full 3-step audio evaluation job."""
        await self._ensure_queue().put(_FullJob(eval_id=eval_id))

    async def enqueue_reevaluate(
        self,
        eval_id: str,
        feedback_language: FeedbackLanguage,
        llm_model: str,
    ) -> None:
        """Enqueue a step-3-only LLM re-evaluation job."""
        await self._ensure_queue().put(
            _ReEvaluateJob(
                eval_id=eval_id,
                feedback_language=feedback_language,
                llm_model=llm_model,
            )
        )

    async def _run_loop(self) -> None:
        queue = self._ensure_queue()
        while True:
            job = await queue.get()
            try:
                if job is None:
                    return
                if isinstance(job, _FullJob):
                    await self._process_full(job.eval_id)
                elif isinstance(job, _ReEvaluateJob):
                    await self._process_reevaluate(
                        job.eval_id,
                        job.feedback_language,
                        job.llm_model,
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Unhandled error in evaluation worker loop")
            finally:
                queue.task_done()

    async def _evaluate_and_save(
        self,
        eval_id: str,
        transcript_text: str,
        words: list[WordItem],
        metrics: AcousticMetrics,
        feedback_language: FeedbackLanguage,
        llm_model: str,
    ) -> None:
        self.repo.update_status(eval_id, EvaluationStatus.evaluating)
        feedback = await asyncio.to_thread(
            evaluate_speech,
            transcript_text,
            metrics,
            feedback_language,
            llm_model,
            self.settings.ollama_base_url,
        )
        feedback = attach_issue_timestamps(
            feedback, words, metrics.low_confidence_words
        )
        score_overall = compute_overall_score(
            feedback.scores.pronunciation,
            feedback.scores.grammar,
            feedback.scores.vocabulary,
            feedback.scores.fluency,
        )
        self.repo.save_evaluation(
            eval_id,
            feedback,
            score_overall,
            feedback_language=feedback_language,
            llm_model=llm_model,
        )

    async def _process_full(self, eval_id: str) -> None:
        record = self.repo.get(eval_id)
        if record is None:
            return

        tmp_wav_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix=f"voice_eval_{eval_id}_",
                suffix=".wav",
                delete=False,
            ) as tmp_file:
                tmp_wav_path = Path(tmp_file.name)

            self.repo.update_status(eval_id, EvaluationStatus.converting)
            duration_sec = await asyncio.to_thread(
                convert_to_wav_and_probe,
                Path(record.audio_path),
                tmp_wav_path,
            )

            self.repo.update_status(eval_id, EvaluationStatus.transcribing)
            transcript = await asyncio.to_thread(
                transcribe_audio,
                tmp_wav_path,
                record.whisper_model,
            )
            metrics = compute_metrics(transcript.words, duration_sec)
            self.repo.save_transcription(
                eval_id,
                duration_sec,
                transcript.text,
                transcript.words,
                metrics,
            )

            await self._evaluate_and_save(
                eval_id=eval_id,
                transcript_text=transcript.text,
                words=transcript.words,
                metrics=metrics,
                feedback_language=record.feedback_language,
                llm_model=record.llm_model,
            )
        except (
            AudioValidationError,
            EmptyTranscriptError,
            OllamaUnavailableError,
            OllamaResponseError,
        ) as exc:
            self.repo.update_status(
                eval_id, EvaluationStatus.failed, error_message=str(exc)
            )
        except Exception as exc:
            logger.exception("Unexpected error processing evaluation %s", eval_id)
            self.repo.update_status(
                eval_id,
                EvaluationStatus.failed,
                error_message=f"Lỗi xử lý không mong muốn: {exc}",
            )
        finally:
            if tmp_wav_path is not None:
                tmp_wav_path.unlink(missing_ok=True)

    async def _process_reevaluate(
        self,
        eval_id: str,
        feedback_language: FeedbackLanguage,
        llm_model: str,
    ) -> None:
        record = self.repo.get(eval_id)
        if record is None:
            return
        if (
            record.transcript_text is None
            or record.words is None
            or record.metrics is None
        ):
            self.repo.update_status(
                eval_id,
                EvaluationStatus.failed,
                error_message="Bài đánh giá chưa có dữ liệu transcript để chấm lại.",
            )
            return

        try:
            await self._evaluate_and_save(
                eval_id=eval_id,
                transcript_text=record.transcript_text,
                words=record.words,
                metrics=record.metrics,
                feedback_language=feedback_language,
                llm_model=llm_model,
            )
        except (OllamaUnavailableError, OllamaResponseError) as exc:
            self.repo.update_status(
                eval_id, EvaluationStatus.failed, error_message=str(exc)
            )
        except Exception as exc:
            logger.exception("Unexpected error re-evaluating %s", eval_id)
            self.repo.update_status(
                eval_id,
                EvaluationStatus.failed,
                error_message=f"Lỗi chấm lại không mong muốn: {exc}",
            )
