import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import importlib.util
from pathlib import Path
import shutil
import uuid

from fastapi import FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.config import Settings
from app.db import EvaluationRepository
from app.models import (
    EvaluationListItem,
    EvaluationRecord,
    EvaluationStatus,
    FeedbackLanguage,
    HealthResponse,
    ReEvaluateRequest,
)
from app.services.audio import MAX_FILE_SIZE_BYTES
from app.services.ollama_service import check_ollama_health
from app.services.tts_service import detect_tts_engine
from app.shadowing_db import ShadowingRepository
from app.shadowing_routes import (
    create_shadowing_router,
    resolve_media_type,
    save_validated_upload,
)
from app.worker import EvaluationWorker

_ACTIVE_STATUSES = {
    EvaluationStatus.queued,
    EvaluationStatus.converting,
    EvaluationStatus.transcribing,
    EvaluationStatus.evaluating,
}


def _resolve_media_type(path: Path) -> str:
    return resolve_media_type(path)


def _get_record_or_404(repo: EvaluationRepository, eval_id: str) -> EvaluationRecord:
    record = repo.get(eval_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đánh giá.")
    return record


async def _save_validated_upload(
    file: UploadFile,
    dest_dir: Path,
    eval_id: str,
) -> tuple[str, Path]:
    """Validate upload extension/size while streaming to disk, returning (filename, path)."""
    return await save_validated_upload(
        file=file,
        dest_dir=dest_dir,
        item_id=eval_id,
        max_file_size_bytes=MAX_FILE_SIZE_BYTES,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Voice Evaluator FastAPI application."""
    app_settings = settings or Settings()
    repo = EvaluationRepository(app_settings.db_path)
    shadowing_repo = ShadowingRepository(app_settings.db_path)
    worker = EvaluationWorker(
        repo=repo,
        settings=app_settings,
        shadowing_repo=shadowing_repo,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        app_settings.ensure_dirs()
        repo.init_db()
        shadowing_repo.init_db()
        repo.mark_stale_jobs_failed()
        shadowing_repo.mark_stale_jobs_failed()
        await worker.start()
        try:
            yield
        finally:
            await worker.stop()

    app = FastAPI(title="Voice Evaluator API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = app_settings
    app.state.repo = repo
    app.state.shadowing_repo = shadowing_repo
    app.state.worker = worker

    @app.get("/api/health", response_model=HealthResponse)
    async def get_health() -> HealthResponse:
        ffmpeg_available = (
            shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
        )
        whisper_ready = importlib.util.find_spec("mlx_whisper") is not None
        yt_dlp_available = (
            shutil.which("yt-dlp") is not None
            or importlib.util.find_spec("yt_dlp") is not None
        )
        tts_engine = detect_tts_engine(app_settings.kokoro_models_dir)
        ollama_connected, ollama_models, error = await asyncio.to_thread(
            check_ollama_health, app_settings.ollama_base_url
        )
        return HealthResponse(
            ffmpeg_available=ffmpeg_available,
            whisper_ready=whisper_ready,
            ollama_connected=ollama_connected,
            ollama_models=ollama_models,
            default_llm_model=app_settings.default_llm_model,
            yt_dlp_available=yt_dlp_available,
            tts_engine=tts_engine,
            error=error,
        )

    app.include_router(
        create_shadowing_router(
            repo=shadowing_repo,
            worker=worker,
            settings=app_settings,
            save_upload=_save_validated_upload,
            resolve_media_type_fn=_resolve_media_type,
        )
    )

    @app.post("/api/evaluations", response_model=EvaluationRecord, status_code=202)
    async def create_evaluation(
        file: UploadFile = File(...),
        title: str | None = Form(default=None),
        feedback_language: FeedbackLanguage = Form(default=FeedbackLanguage.vi),
        llm_model: str | None = Form(default=None),
    ) -> EvaluationRecord:
        eval_id = str(uuid.uuid4())
        audio_filename, audio_path = await _save_validated_upload(
            file=file,
            dest_dir=app_settings.audio_dir,
            eval_id=eval_id,
        )
        resolved_title = (
            title.strip()
            if title and title.strip()
            else f"Practice {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        )
        resolved_llm = (
            llm_model.strip()
            if llm_model and llm_model.strip()
            else app_settings.default_llm_model
        )
        record = repo.create(
            eval_id=eval_id,
            title=resolved_title,
            audio_filename=audio_filename,
            audio_path=str(audio_path),
            feedback_language=feedback_language,
            whisper_model=app_settings.whisper_model,
            llm_model=resolved_llm,
        )
        await worker.enqueue_full(eval_id)
        return record

    @app.get("/api/evaluations", response_model=list[EvaluationListItem])
    async def list_evaluations(
        q: str | None = Query(default=None),
    ) -> list[EvaluationListItem]:
        return repo.list_all(q=q)

    @app.get("/api/evaluations/{eval_id}", response_model=EvaluationRecord)
    async def get_evaluation(eval_id: str) -> EvaluationRecord:
        return _get_record_or_404(repo, eval_id)

    @app.get("/api/evaluations/{eval_id}/audio")
    async def get_evaluation_audio(eval_id: str) -> FileResponse:
        record = _get_record_or_404(repo, eval_id)
        audio_path = Path(record.audio_path)
        if not audio_path.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy file audio.")
        return FileResponse(
            path=audio_path,
            media_type=_resolve_media_type(audio_path),
            filename=record.audio_filename,
        )

    @app.post(
        "/api/evaluations/{eval_id}/re-evaluate",
        response_model=EvaluationRecord,
        status_code=202,
    )
    async def re_evaluate(
        eval_id: str,
        payload: ReEvaluateRequest,
    ) -> EvaluationRecord:
        record = _get_record_or_404(repo, eval_id)
        if record.status in _ACTIVE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail="Bài đánh giá đang được xử lý. Vui lòng đợi hoàn tất.",
            )
        if (
            record.transcript_text is None
            or record.words is None
            or record.metrics is None
        ):
            raise HTTPException(
                status_code=400,
                detail="Bài đánh giá chưa có dữ liệu transcript để chấm lại.",
            )

        target_model = (
            payload.llm_model.strip()
            if payload.llm_model and payload.llm_model.strip()
            else record.llm_model
        )
        repo.update_status(eval_id, EvaluationStatus.queued)
        await worker.enqueue_reevaluate(
            eval_id=eval_id,
            feedback_language=payload.feedback_language,
            llm_model=target_model,
        )
        return _get_record_or_404(repo, eval_id)

    @app.delete("/api/evaluations/{eval_id}", status_code=204)
    async def delete_evaluation(eval_id: str) -> Response:
        deleted = repo.delete(eval_id)
        if deleted is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài đánh giá.")
        Path(deleted.audio_path).unlink(missing_ok=True)
        return Response(status_code=204)

    return app


app = create_app()
