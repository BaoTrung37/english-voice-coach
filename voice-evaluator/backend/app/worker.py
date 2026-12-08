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
from app.services.shadowing_aligner import (
    ShadowingValidationError,
    align_shadowing_words,
    compute_shadowing_overall_score,
    segment_text_into_sentences,
    segment_words_into_sentences,
)
from app.services.shadowing_ollama import evaluate_shadowing_attempt
from app.services.tts_service import TTSError, synthesize_sentences_audio
from app.services.whisper_service import EmptyTranscriptError, transcribe_audio
from app.services.youtube_service import YouTubeError, download_youtube_audio
from app.shadowing_db import ShadowingRepository
from app.shadowing_models import (
    ShadowingAttemptStatus,
    ShadowingMaterialStatus,
    ShadowingSourceType,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _FullJob:
    eval_id: str


@dataclass(frozen=True)
class _ReEvaluateJob:
    eval_id: str
    feedback_language: FeedbackLanguage
    llm_model: str


@dataclass(frozen=True)
class _ShadowingMaterialJob:
    material_id: str
    start_sec: float = 0.0
    end_sec: float | None = None
    source_text: str | None = None
    use_yt_title: bool = False


@dataclass(frozen=True)
class _ShadowingAttemptJob:
    attempt_id: str


_QueueItem = (
    _FullJob
    | _ReEvaluateJob
    | _ShadowingMaterialJob
    | _ShadowingAttemptJob
    | None
)


class EvaluationWorker:
    """Sequential asyncio background worker executing evaluation and shadowing pipelines."""

    def __init__(
        self,
        repo: EvaluationRepository,
        settings: Settings,
        shadowing_repo: ShadowingRepository | None = None,
    ) -> None:
        self.repo = repo
        self.settings = settings
        self.shadowing_repo = shadowing_repo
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

    async def enqueue_shadowing_material(
        self,
        material_id: str,
        *,
        start_sec: float = 0.0,
        end_sec: float | None = None,
        source_text: str | None = None,
        use_yt_title: bool = False,
    ) -> None:
        """Enqueue a shadowing material preparation job (YouTube, TTS, or audio upload)."""
        await self._ensure_queue().put(
            _ShadowingMaterialJob(
                material_id=material_id,
                start_sec=start_sec,
                end_sec=end_sec,
                source_text=source_text,
                use_yt_title=use_yt_title,
            )
        )

    async def enqueue_shadowing_attempt(self, attempt_id: str) -> None:
        """Enqueue a shadowing attempt evaluation job."""
        await self._ensure_queue().put(_ShadowingAttemptJob(attempt_id=attempt_id))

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
                elif isinstance(job, _ShadowingMaterialJob):
                    await self._process_shadowing_material(job)
                elif isinstance(job, _ShadowingAttemptJob):
                    await self._process_shadowing_attempt(job.attempt_id)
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

    async def _transcribe_material_audio(
        self,
        material_id: str,
        wav_path: Path,
        duration_sec: float,
        was_trimmed: bool,
        title: str | None = None,
        audio_path: str | None = None,
    ) -> None:
        assert self.shadowing_repo is not None
        self.shadowing_repo.update_material_status(
            material_id,
            ShadowingMaterialStatus.transcribing,
            title=title,
        )
        transcript = await asyncio.to_thread(
            transcribe_audio,
            wav_path,
            self.settings.whisper_model,
        )
        sentences = segment_words_into_sentences(transcript.words)
        full_text = " ".join(s.text for s in sentences) if sentences else transcript.text
        ref_wpm = compute_metrics(transcript.words, duration_sec).wpm
        self.shadowing_repo.save_material_ready(
            material_id=material_id,
            duration_sec=duration_sec,
            ref_wpm=ref_wpm,
            was_trimmed=was_trimmed,
            full_text=full_text,
            sentences=sentences,
            title=title,
            audio_path=audio_path,
        )

    async def _process_shadowing_material(self, job: _ShadowingMaterialJob) -> None:
        if self.shadowing_repo is None:
            return
        record = self.shadowing_repo.get_material(job.material_id)
        if record is None:
            return

        tmp_wav_path: Path | None = None
        try:
            if record.source_type == ShadowingSourceType.youtube:
                self.shadowing_repo.update_material_status(
                    record.id, ShadowingMaterialStatus.downloading
                )
                yt_kwargs = (
                    {"cookies_file": self.settings.ytdlp_cookies_file}
                    if self.settings.ytdlp_cookies_file is not None
                    else {}
                )
                wav_path, duration_sec, was_trimmed, yt_title = await asyncio.to_thread(
                    download_youtube_audio,
                    record.source_url or "",
                    self.settings.shadowing_materials_dir,
                    record.id,
                    job.start_sec,
                    job.end_sec,
                    **yt_kwargs,
                )
                resolved_title = yt_title if job.use_yt_title and yt_title else None
                await self._transcribe_material_audio(
                    material_id=record.id,
                    wav_path=wav_path,
                    duration_sec=duration_sec,
                    was_trimmed=was_trimmed,
                    title=resolved_title,
                    audio_path=str(wav_path),
                )
                return

            if record.source_type == ShadowingSourceType.text:
                self.shadowing_repo.update_material_status(
                    record.id, ShadowingMaterialStatus.synthesizing
                )
                raw_text = (
                    job.source_text
                    if job.source_text is not None
                    else (record.full_text or "")
                )
                sentence_texts = segment_text_into_sentences(raw_text)
                out_wav_path = Path(record.audio_path)
                voice_id = record.voice_id or "af_heart"
                sentences, total_duration, ref_wpm = await asyncio.to_thread(
                    synthesize_sentences_audio,
                    sentence_texts,
                    voice_id,
                    out_wav_path,
                    self.settings.kokoro_models_dir,
                )
                full_text = " ".join(s.text for s in sentences)
                self.shadowing_repo.save_material_ready(
                    material_id=record.id,
                    duration_sec=total_duration,
                    ref_wpm=ref_wpm,
                    was_trimmed=False,
                    full_text=full_text,
                    sentences=sentences,
                    audio_path=str(out_wav_path),
                )
                return

            # ShadowingSourceType.audio
            with tempfile.NamedTemporaryFile(
                prefix=f"shadow_mat_{record.id}_",
                suffix=".wav",
                delete=False,
            ) as tmp_file:
                tmp_wav_path = Path(tmp_file.name)

            self.shadowing_repo.update_material_status(
                record.id, ShadowingMaterialStatus.converting
            )
            duration_sec = await asyncio.to_thread(
                convert_to_wav_and_probe,
                Path(record.audio_path),
                tmp_wav_path,
                min_duration_sec=2.0,
                max_duration_sec=300.0,
            )
            await self._transcribe_material_audio(
                material_id=record.id,
                wav_path=tmp_wav_path,
                duration_sec=duration_sec,
                was_trimmed=False,
            )
        except (
            YouTubeError,
            TTSError,
            ShadowingValidationError,
            AudioValidationError,
            EmptyTranscriptError,
        ) as exc:
            self.shadowing_repo.update_material_status(
                record.id,
                ShadowingMaterialStatus.failed,
                error_message=str(exc),
            )
        except Exception as exc:
            logger.exception("Unexpected error processing shadowing material %s", record.id)
            self.shadowing_repo.update_material_status(
                record.id,
                ShadowingMaterialStatus.failed,
                error_message=f"Lỗi xử lý bài mẫu không mong muốn: {exc}",
            )
        finally:
            if tmp_wav_path is not None:
                tmp_wav_path.unlink(missing_ok=True)

    async def _process_shadowing_attempt(self, attempt_id: str) -> None:
        if self.shadowing_repo is None:
            return
        attempt = self.shadowing_repo.get_attempt(attempt_id)
        if attempt is None:
            return

        tmp_wav_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix=f"shadow_att_{attempt_id}_",
                suffix=".wav",
                delete=False,
            ) as tmp_file:
                tmp_wav_path = Path(tmp_file.name)

            self.shadowing_repo.update_attempt_status(
                attempt_id, ShadowingAttemptStatus.converting
            )
            duration_sec = await asyncio.to_thread(
                convert_to_wav_and_probe,
                Path(attempt.audio_path),
                tmp_wav_path,
                min_duration_sec=0.8,
                max_duration_sec=360.0,
            )

            self.shadowing_repo.update_attempt_status(
                attempt_id, ShadowingAttemptStatus.transcribing
            )
            transcript = await asyncio.to_thread(
                transcribe_audio,
                tmp_wav_path,
                self.settings.whisper_model,
            )
            metrics = compute_metrics(transcript.words, duration_sec)
            word_diff, score_accuracy = align_shadowing_words(
                attempt.reference_text, transcript.words
            )
            self.shadowing_repo.save_attempt_transcription(
                attempt_id=attempt_id,
                duration_sec=duration_sec,
                spoken_text=transcript.text,
                words=transcript.words,
                word_diff=word_diff,
                metrics=metrics,
            )

            self.shadowing_repo.update_attempt_status(
                attempt_id, ShadowingAttemptStatus.evaluating
            )
            ref_wpm = attempt.ref_wpm if attempt.ref_wpm is not None else 0.0
            ref_duration_sec = (
                attempt.ref_duration_sec
                if attempt.ref_duration_sec is not None
                else duration_sec
            )
            feedback = await asyncio.to_thread(
                evaluate_shadowing_attempt,
                attempt.reference_text,
                transcript.text,
                word_diff,
                metrics,
                ref_wpm,
                ref_duration_sec,
                duration_sec,
                attempt.feedback_language,
                attempt.llm_model,
                self.settings.ollama_base_url,
            )
            score_overall = compute_shadowing_overall_score(
                score_accuracy,
                feedback.pronunciation_score,
                feedback.rhythm_fluency_score,
            )
            self.shadowing_repo.save_attempt_evaluation(
                attempt_id=attempt_id,
                feedback=feedback,
                score_overall=score_overall,
                score_accuracy=score_accuracy,
            )
        except (
            AudioValidationError,
            EmptyTranscriptError,
            OllamaUnavailableError,
            OllamaResponseError,
        ) as exc:
            self.shadowing_repo.update_attempt_status(
                attempt_id, ShadowingAttemptStatus.failed, error_message=str(exc)
            )
        except Exception as exc:
            logger.exception("Unexpected error processing shadowing attempt %s", attempt_id)
            self.shadowing_repo.update_attempt_status(
                attempt_id,
                ShadowingAttemptStatus.failed,
                error_message=f"Lỗi xử lý lần nhại không mong muốn: {exc}",
            )
        finally:
            if tmp_wav_path is not None:
                tmp_wav_path.unlink(missing_ok=True)
