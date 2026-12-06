import math
import subprocess
from pathlib import Path

ALLOWED_EXTENSIONS = {".mp3", ".wav", ".m4a", ".webm", ".ogg"}
MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024
MIN_DURATION_SEC = 2.0
MAX_DURATION_SEC = 900.0


class AudioValidationError(Exception):
    """Raised when an uploaded audio file fails format, size, or duration validation."""


def validate_upload_metadata(filename: str, size_bytes: int) -> str:
    """Validate upload filename extension and byte size, returning lowercase extension."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed_list = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise AudioValidationError(
            f"Định dạng file không được hỗ trợ ({ext or 'không rõ'}). Chỉ chấp nhận: {allowed_list}."
        )
    if size_bytes <= 0:
        raise AudioValidationError("File audio rỗng (0 bytes).")
    if size_bytes > MAX_FILE_SIZE_BYTES:
        raise AudioValidationError("Dung lượng file vượt quá giới hạn tối đa 50 MB.")
    return ext


def _run_subprocess(cmd: list[str], tool_label: str) -> subprocess.CompletedProcess[str]:
    """Execute an external audio CLI command and wrap failures as AudioValidationError."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise AudioValidationError(
            f"Không tìm thấy công cụ {tool_label}. Vui lòng cài đặt ffmpeg qua Homebrew."
        ) from exc
    except subprocess.SubprocessError as exc:
        raise AudioValidationError(f"Lỗi khi chạy {tool_label}: {exc}") from exc

    if result.returncode != 0:
        detail = (result.stderr or "").strip() or "lỗi không xác định"
        raise AudioValidationError(f"Không thể xử lý audio bằng {tool_label}: {detail}")
    return result


def convert_to_wav_and_probe(
    input_path: Path,
    output_wav_path: Path,
    min_duration_sec: float = MIN_DURATION_SEC,
    max_duration_sec: float = MAX_DURATION_SEC,
) -> float:
    """Convert input audio to 16kHz mono PCM WAV and validate duration bounds."""
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(output_wav_path),
    ]
    _run_subprocess(ffmpeg_cmd, "ffmpeg")

    ffprobe_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(output_wav_path),
    ]
    probe_result = _run_subprocess(ffprobe_cmd, "ffprobe")

    raw_duration = (probe_result.stdout or "").strip()
    try:
        duration_sec = float(raw_duration)
    except ValueError as exc:
        raise AudioValidationError("Không đọc được thời lượng audio hợp lệ.") from exc

    if not math.isfinite(duration_sec):
        raise AudioValidationError("Không đọc được thời lượng audio hợp lệ.")

    if duration_sec < min_duration_sec:
        min_label = "2 giây" if min_duration_sec == MIN_DURATION_SEC else f"{min_duration_sec:g} giây"
        raise AudioValidationError(
            f"Audio quá ngắn ({duration_sec:.1f}s). Thời lượng tối thiểu là {min_label}."
        )
    if duration_sec > max_duration_sec:
        max_label = (
            "15 phút (900 giây)"
            if max_duration_sec == MAX_DURATION_SEC
            else f"{max_duration_sec:g} giây"
        )
        raise AudioValidationError(
            f"Audio quá dài ({duration_sec:.1f}s). Thời lượng tối đa là {max_label}."
        )

    return duration_sec
