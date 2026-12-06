import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Literal

from app.shadowing_models import ShadowingSentence

KOKORO_VOICES = {"af_heart", "am_michael", "bf_emma", "bm_george"}
MACOS_SAY_VOICE_MAP = {
    "af_heart": "Samantha",
    "am_michael": "Samantha",
    "bf_emma": "Daniel",
    "bm_george": "Daniel",
}
PAUSE_BETWEEN_SENTENCES_SEC = 0.35
TARGET_SAMPLE_RATE = 16000


class TTSError(Exception):
    """Raised when local text-to-speech synthesis fails or no engine is available."""


def detect_tts_engine(kokoro_dir: Path) -> Literal["kokoro", "macos_say", "none"]:
    """Detect available local TTS engine, preferring Kokoro ONNX over macOS say."""
    onnx_path = kokoro_dir / "kokoro-v1.0.onnx"
    voices_path = kokoro_dir / "voices-v1.0.bin"
    if onnx_path.is_file() and voices_path.is_file():
        return "kokoro"
    if shutil.which("say") is not None:
        return "macos_say"
    return "none"


def _run_subprocess(cmd: list[str], tool_label: str) -> None:
    """Execute a local TTS or ffmpeg CLI command and wrap failures as TTSError."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise TTSError(f"Không tìm thấy công cụ {tool_label}.") from exc
    except subprocess.SubprocessError as exc:
        raise TTSError(f"Lỗi khi chạy {tool_label}: {exc}") from exc

    if result.returncode != 0:
        detail = (result.stderr or "").strip() or "lỗi không xác định"
        raise TTSError(f"Không thể tổng hợp giọng nói bằng {tool_label}: {detail}")


def _convert_to_target_wav(src_path: Path, out_wav: Path) -> None:
    """Convert an intermediate audio file to 16kHz mono 16-bit PCM WAV."""
    _run_subprocess(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_path),
            "-ac",
            "1",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        "ffmpeg",
    )


def _render_macos_say_wav(sentence: str, voice_id: str, out_wav: Path) -> None:
    """Synthesize a single sentence using macOS `say` and normalize to 16kHz mono PCM WAV."""
    macos_voice = MACOS_SAY_VOICE_MAP.get(voice_id, "Samantha")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_wav.parent, prefix="say_") as tmpdir:
        tmp_dir = Path(tmpdir)
        txt_path = tmp_dir / "sentence.txt"
        aiff_path = tmp_dir / "sentence.aiff"
        txt_path.write_text(sentence, encoding="utf-8")

        _run_subprocess(["say", "-v", macos_voice, "-f", str(txt_path), "-o", str(aiff_path)], "say")
        _convert_to_target_wav(aiff_path, out_wav)


def _load_kokoro(kokoro_dir: Path):
    """Load a Kokoro ONNX synthesizer instance from the local model directory."""
    try:
        from kokoro_onnx import Kokoro
    except ImportError as exc:
        raise TTSError("Thiếu thư viện kokoro_onnx trong môi trường Python.") from exc

    onnx_path = kokoro_dir / "kokoro-v1.0.onnx"
    voices_path = kokoro_dir / "voices-v1.0.bin"
    try:
        return Kokoro(str(onnx_path), str(voices_path))
    except Exception as exc:
        raise TTSError(f"Không thể khởi tạo model Kokoro: {exc}") from exc


def _render_kokoro_wav(kokoro, sentence: str, voice_id: str, out_wav: Path) -> None:
    """Synthesize a single sentence with Kokoro ONNX and convert to 16kHz mono PCM WAV."""
    try:
        import soundfile as sf
    except ImportError as exc:
        raise TTSError("Thiếu thư viện soundfile trong môi trường Python.") from exc

    lang = "en-gb" if voice_id.startswith("b") else "en-us"
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_wav.parent, prefix="kokoro_") as tmpdir:
        raw_wav = Path(tmpdir) / "raw.wav"
        try:
            samples, sample_rate = kokoro.create(sentence, voice=voice_id, speed=1.0, lang=lang)
            sf.write(str(raw_wav), samples, sample_rate)
        except Exception as exc:
            raise TTSError(f"Kokoro TTS thất bại: {exc}") from exc

        _convert_to_target_wav(raw_wav, out_wav)


def synthesize_sentences_audio(
    sentences: list[str],
    voice_id: str,
    output_wav_path: Path,
    kokoro_dir: Path,
) -> tuple[list[ShadowingSentence], float, float]:
    """Synthesize sentences with 0.35s pauses into one WAV and return exact sentence timings."""
    cleaned_sentences = [s.strip() for s in sentences if s and s.strip()]
    if not cleaned_sentences:
        raise TTSError("Không có câu hợp lệ để tổng hợp giọng đọc.")
    if voice_id not in KOKORO_VOICES:
        raise TTSError(f"Giọng đọc không được hỗ trợ: {voice_id}.")

    engine = detect_tts_engine(kokoro_dir)
    if engine == "none":
        raise TTSError("Không có TTS engine khả dụng (thiếu model Kokoro và lệnh macOS say).")

    kokoro_instance = _load_kokoro(kokoro_dir) if engine == "kokoro" else None

    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    built_sentences: list[ShadowingSentence] = []
    pcm_chunks: list[bytes] = []
    wav_params: tuple[int, int, int] | None = None
    cursor_sec = 0.0
    total_word_count = 0

    with tempfile.TemporaryDirectory(dir=output_wav_path.parent, prefix="tts_seg_") as tmpdir:
        tmp_dir = Path(tmpdir)
        for idx, sentence_text in enumerate(cleaned_sentences):
            seg_wav = tmp_dir / f"seg_{idx}.wav"
            if engine == "kokoro":
                _render_kokoro_wav(kokoro_instance, sentence_text, voice_id, seg_wav)
            else:
                _render_macos_say_wav(sentence_text, voice_id, seg_wav)

            with wave.open(str(seg_wav), "rb") as wf:
                nchannels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                nframes = wf.getnframes()
                frames = wf.readframes(nframes)

            if wav_params is None:
                wav_params = (nchannels, sampwidth, framerate)
            elif (nchannels, sampwidth, framerate) != wav_params:
                raise TTSError("Thông số WAV giữa các câu không đồng nhất.")

            seg_duration = nframes / float(framerate)
            start_sec = round(cursor_sec, 3)
            end_sec = round(cursor_sec + seg_duration, 3)

            built_sentences.append(
                ShadowingSentence(
                    index=idx,
                    text=sentence_text,
                    start=start_sec,
                    end=end_sec,
                    words=[],
                )
            )
            pcm_chunks.append(frames)
            cursor_sec += seg_duration
            total_word_count += len(sentence_text.split())

            if idx < len(cleaned_sentences) - 1:
                silence_frames = int(round(PAUSE_BETWEEN_SENTENCES_SEC * framerate))
                pcm_chunks.append(b"\x00" * (silence_frames * nchannels * sampwidth))
                cursor_sec += silence_frames / float(framerate)

    assert wav_params is not None
    nchannels, sampwidth, framerate = wav_params
    with wave.open(str(output_wav_path), "wb") as out_wf:
        out_wf.setnchannels(nchannels)
        out_wf.setsampwidth(sampwidth)
        out_wf.setframerate(framerate)
        out_wf.writeframes(b"".join(pcm_chunks))

    total_duration = round(cursor_sec, 3)
    ref_wpm = round((total_word_count / total_duration) * 60.0, 1) if total_duration > 0 else 0.0
    return built_sentences, total_duration, ref_wpm
