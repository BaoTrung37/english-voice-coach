from collections.abc import Awaitable, Callable
from datetime import datetime
import math
import mimetypes
from pathlib import Path
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from app.config import Settings
from app.models import FeedbackLanguage
from app.services.audio import (
    AudioValidationError,
    MAX_FILE_SIZE_BYTES,
    validate_upload_metadata,
)
from app.services.shadowing_aligner import (
    ShadowingValidationError,
    segment_text_into_sentences,
)
from app.services.tts_service import KOKORO_VOICES
from app.services.youtube_service import (
    MIN_YOUTUBE_CLIP_SEC,
    YouTubeError,
    validate_youtube_url,
)
from app.shadowing_db import ShadowingRepository
from app.shadowing_models import (
    CreateTextMaterialRequest,
    CreateYouTubeMaterialRequest,
    ShadowingAttemptListItem,
    ShadowingAttemptRecord,
    ShadowingMaterialListItem,
    ShadowingMaterialRecord,
    ShadowingMaterialStatus,
    ShadowingSourceType,
    UpdateSentenceRequest,
)
from app.worker import EvaluationWorker

SaveUploadFn = Callable[[UploadFile, Path, str], Awaitable[tuple[str, Path]]]
ResolveMediaTypeFn = Callable[[Path], str]

_DEFAULT_AUDIO_MEDIA_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
}
_UPLOAD_CHUNK_BYTES = 1024 * 1024


def resolve_media_type(path: Path) -> str:
    """Resolve an audio file's HTTP Content-Type from its extension or mimetype."""
    ext = path.suffix.lower()
    if ext in _DEFAULT_AUDIO_MEDIA_TYPES:
        return _DEFAULT_AUDIO_MEDIA_TYPES[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


async def save_validated_upload(
    file: UploadFile,
    dest_dir: Path,
    item_id: str,
    max_file_size_bytes: int = MAX_FILE_SIZE_BYTES,
) -> tuple[str, Path]:
    """Validate upload extension/size while streaming to disk, returning (filename, path)."""
    raw_filename = file.filename or ""
    try:
        ext = validate_upload_metadata(raw_filename, 1)
    except AudioValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    dest_dir.mkdir(parents=True, exist_ok=True)
    audio_path = dest_dir / f"{item_id}{ext}"
    total_bytes = 0
    try:
        with audio_path.open("wb") as out_file:
            while True:
                chunk = await file.read(_UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_file_size_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail="Dung lượng file vượt quá giới hạn tối đa 50 MB.",
                    )
                out_file.write(chunk)
        validate_upload_metadata(raw_filename, total_bytes)
    except HTTPException:
        audio_path.unlink(missing_ok=True)
        raise
    except AudioValidationError as exc:
        audio_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        audio_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Không thể lưu file audio: {exc}") from exc

    return raw_filename, audio_path


def _get_material_or_404(
    repo: ShadowingRepository, material_id: str
) -> ShadowingMaterialRecord:
    record = repo.get_material(material_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài mẫu Shadowing.")
    return record


def _get_attempt_or_404(
    repo: ShadowingRepository, attempt_id: str
) -> ShadowingAttemptRecord:
    record = repo.get_attempt(attempt_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lần luyện Shadowing.")
    return record


def create_shadowing_router(
    repo: ShadowingRepository,
    worker: EvaluationWorker,
    settings: Settings,
    save_upload: SaveUploadFn | None = None,
    resolve_media_type_fn: ResolveMediaTypeFn | None = None,
) -> APIRouter:
    """Create the FastAPI router exposing all /api/shadowing/* endpoints."""
    router = APIRouter(prefix="/api/shadowing", tags=["shadowing"])
    upload_helper = save_upload or save_validated_upload
    media_type_helper = resolve_media_type_fn or resolve_media_type

    @router.post(
        "/materials/youtube",
        response_model=ShadowingMaterialRecord,
        status_code=202,
    )
    async def create_youtube_material(
        payload: CreateYouTubeMaterialRequest,
    ) -> ShadowingMaterialRecord:
        try:
            validated_url = validate_youtube_url(payload.url)
        except YouTubeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if not math.isfinite(payload.start_sec) or payload.start_sec < 0:
            raise HTTPException(status_code=400, detail="Mốc bắt đầu (start_sec) phải >= 0.")

        if payload.end_sec is not None:
            if not math.isfinite(payload.end_sec) or payload.end_sec <= payload.start_sec:
                raise HTTPException(
                    status_code=400,
                    detail="Mốc kết thúc (end_sec) phải lớn hơn mốc bắt đầu.",
                )
            if (payload.end_sec - payload.start_sec) < MIN_YOUTUBE_CLIP_SEC:
                raise HTTPException(
                    status_code=400,
                    detail=f"Đoạn video quá ngắn (tối thiểu {MIN_YOUTUBE_CLIP_SEC:.0f} giây).",
                )

        material_id = str(uuid.uuid4())
        audio_path = settings.shadowing_materials_dir / f"{material_id}.wav"
        has_custom_title = bool(payload.title and payload.title.strip())
        resolved_title = (
            payload.title.strip()
            if has_custom_title and payload.title is not None
            else f"YouTube {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        )

        record = repo.create_material(
            material_id=material_id,
            title=resolved_title,
            source_type=ShadowingSourceType.youtube,
            source_url=validated_url,
            voice_id=None,
            audio_path=str(audio_path),
        )
        await worker.enqueue_shadowing_material(
            material_id,
            start_sec=payload.start_sec,
            end_sec=payload.end_sec,
            use_yt_title=not has_custom_title,
        )
        return record

    @router.post(
        "/materials/text",
        response_model=ShadowingMaterialRecord,
        status_code=202,
    )
    async def create_text_material(
        payload: CreateTextMaterialRequest,
    ) -> ShadowingMaterialRecord:
        try:
            segment_text_into_sentences(payload.text)
        except ShadowingValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if payload.voice_id not in KOKORO_VOICES:
            raise HTTPException(
                status_code=400,
                detail=f"Giọng đọc không được hỗ trợ: {payload.voice_id}.",
            )

        material_id = str(uuid.uuid4())
        audio_path = settings.shadowing_materials_dir / f"{material_id}.wav"
        resolved_title = (
            payload.title.strip()
            if payload.title and payload.title.strip()
            else f"Text {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        )

        record = repo.create_material(
            material_id=material_id,
            title=resolved_title,
            source_type=ShadowingSourceType.text,
            source_url=None,
            voice_id=payload.voice_id,
            audio_path=str(audio_path),
        )
        await worker.enqueue_shadowing_material(
            material_id,
            source_text=payload.text,
        )
        return record

    @router.post(
        "/materials/audio",
        response_model=ShadowingMaterialRecord,
        status_code=202,
    )
    async def create_audio_material(
        file: UploadFile = File(...),
        title: str | None = Form(default=None),
    ) -> ShadowingMaterialRecord:
        material_id = str(uuid.uuid4())
        audio_filename, audio_path = await upload_helper(
            file,
            settings.shadowing_materials_dir,
            material_id,
        )
        resolved_title = (
            title.strip()
            if title and title.strip()
            else (Path(audio_filename).stem or f"Audio {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        )

        record = repo.create_material(
            material_id=material_id,
            title=resolved_title,
            source_type=ShadowingSourceType.audio,
            source_url=None,
            voice_id=None,
            audio_path=str(audio_path),
        )
        await worker.enqueue_shadowing_material(material_id)
        return record

    @router.get("/materials", response_model=list[ShadowingMaterialListItem])
    async def list_materials() -> list[ShadowingMaterialListItem]:
        return repo.list_materials()

    @router.get("/materials/{material_id}", response_model=ShadowingMaterialRecord)
    async def get_material(material_id: str) -> ShadowingMaterialRecord:
        return _get_material_or_404(repo, material_id)

    @router.patch(
        "/materials/{material_id}/sentences/{sentence_index}",
        response_model=ShadowingMaterialRecord,
    )
    async def update_sentence(
        material_id: str,
        sentence_index: int,
        payload: UpdateSentenceRequest,
    ) -> ShadowingMaterialRecord:
        _get_material_or_404(repo, material_id)
        try:
            updated = repo.update_sentence_text(material_id, sentence_index, payload.text)
        except ValueError as exc:
            message = str(exc)
            if "not found" in message.lower():
                raise HTTPException(
                    status_code=404, detail=f"Không tìm thấy câu số {sentence_index}."
                ) from exc
            raise HTTPException(
                status_code=400, detail="Nội dung câu mẫu không được để trống."
            ) from exc

        if updated is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài mẫu Shadowing.")
        return updated

    @router.get("/materials/{material_id}/audio")
    async def get_material_audio(material_id: str) -> FileResponse:
        record = _get_material_or_404(repo, material_id)
        audio_path = Path(record.audio_path)
        if not audio_path.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy file audio bài mẫu.")
        return FileResponse(
            path=audio_path,
            media_type=media_type_helper(audio_path),
            filename=audio_path.name,
        )

    @router.delete("/materials/{material_id}", status_code=204)
    async def delete_material(material_id: str) -> Response:
        _get_material_or_404(repo, material_id)
        paths_to_remove = repo.delete_material(material_id)
        for path_str in paths_to_remove:
            Path(path_str).unlink(missing_ok=True)
        return Response(status_code=204)

    @router.post(
        "/materials/{material_id}/attempts",
        response_model=ShadowingAttemptRecord,
        status_code=202,
    )
    async def create_attempt(
        material_id: str,
        file: UploadFile = File(...),
        sentence_index: int | None = Form(default=None),
        feedback_language: FeedbackLanguage = Form(default=FeedbackLanguage.vi),
        llm_model: str | None = Form(default=None),
    ) -> ShadowingAttemptRecord:
        material = _get_material_or_404(repo, material_id)
        if material.status != ShadowingMaterialStatus.ready:
            raise HTTPException(
                status_code=409,
                detail="Bài mẫu chưa sẵn sàng để luyện tập.",
            )

        if sentence_index is not None:
            target = next(
                (s for s in material.sentences if s.index == sentence_index), None
            )
            if target is None:
                raise HTTPException(
                    status_code=404, detail=f"Không tìm thấy câu số {sentence_index}."
                )
            reference_text = target.text
            ref_duration_sec = round(max(0.0, target.end - target.start), 3)
            if ref_duration_sec > 0.0:
                ref_wpm = round(
                    (len(reference_text.split()) / ref_duration_sec) * 60.0, 1
                )
            else:
                ref_wpm = material.ref_wpm or 0.0
        else:
            reference_text = (
                material.full_text or " ".join(s.text for s in material.sentences)
            ).strip()
            if not reference_text:
                raise HTTPException(
                    status_code=400,
                    detail="Bài mẫu chưa có nội dung văn bản để đối chiếu.",
                )
            ref_duration_sec = material.duration_sec
            ref_wpm = material.ref_wpm

        attempt_id = str(uuid.uuid4())
        _, audio_path = await upload_helper(
            file,
            settings.shadowing_attempts_dir,
            attempt_id,
        )
        resolved_llm = (
            llm_model.strip()
            if llm_model and llm_model.strip()
            else settings.default_llm_model
        )
        attempt = repo.create_attempt(
            attempt_id=attempt_id,
            material_id=material_id,
            sentence_index=sentence_index,
            reference_text=reference_text,
            ref_duration_sec=ref_duration_sec,
            ref_wpm=ref_wpm,
            audio_path=str(audio_path),
            feedback_language=feedback_language,
            llm_model=resolved_llm,
        )
        await worker.enqueue_shadowing_attempt(attempt_id)
        return attempt

    @router.get(
        "/materials/{material_id}/attempts",
        response_model=list[ShadowingAttemptListItem],
    )
    async def list_attempts(material_id: str) -> list[ShadowingAttemptListItem]:
        _get_material_or_404(repo, material_id)
        return repo.list_attempts(material_id)

    @router.get("/attempts/{attempt_id}", response_model=ShadowingAttemptRecord)
    async def get_attempt(attempt_id: str) -> ShadowingAttemptRecord:
        return _get_attempt_or_404(repo, attempt_id)

    @router.get("/attempts/{attempt_id}/audio")
    async def get_attempt_audio(attempt_id: str) -> FileResponse:
        attempt = _get_attempt_or_404(repo, attempt_id)
        audio_path = Path(attempt.audio_path)
        if not audio_path.is_file():
            raise HTTPException(status_code=404, detail="Không tìm thấy file audio lần luyện.")
        return FileResponse(
            path=audio_path,
            media_type=media_type_helper(audio_path),
            filename=audio_path.name,
        )

    @router.delete("/attempts/{attempt_id}", status_code=204)
    async def delete_attempt(attempt_id: str) -> Response:
        audio_path = repo.delete_attempt(attempt_id)
        if audio_path is None:
            raise HTTPException(
                status_code=404, detail="Không tìm thấy lần luyện Shadowing."
            )
        Path(audio_path).unlink(missing_ok=True)
        return Response(status_code=204)

    return router
