from pathlib import Path
from pydantic import BaseModel, Field
from app.models import WordItem


class EmptyTranscriptError(Exception):
    """Raised when Whisper produces no usable English speech transcript."""


class TranscriptResult(BaseModel):
    text: str
    words: list[WordItem] = Field(default_factory=list)


def transcribe_audio(wav_path: Path, model_name: str) -> TranscriptResult:
    """Transcribe a 16kHz mono WAV file with mlx-whisper and return normalized words."""
    import mlx_whisper

    raw = mlx_whisper.transcribe(
        str(wav_path),
        path_or_hf_repo=model_name,
        language="en",
        word_timestamps=True,
    )

    text = str(raw.get("text") or "").strip()
    words: list[WordItem] = []

    for segment in raw.get("segments") or []:
        for item in segment.get("words") or []:
            word_text = str(item.get("word") or "").strip()
            if not word_text:
                continue
            words.append(
                WordItem(
                    index=len(words),
                    word=word_text,
                    start=float(item.get("start", 0.0)),
                    end=float(item.get("end", 0.0)),
                    probability=float(item.get("probability", 0.0)),
                )
            )

    if not text or not words:
        raise EmptyTranscriptError("Không phát hiện được giọng nói tiếng Anh rõ ràng trong audio")

    return TranscriptResult(text=text, words=words)
