import importlib.util
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

MAX_YOUTUBE_CLIP_SEC = 180.0
MIN_YOUTUBE_CLIP_SEC = 2.0
ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
}


class YouTubeError(Exception):
    """Raised when a YouTube URL is invalid or audio extraction fails."""


def validate_youtube_url(url: str) -> str:
    """Validate that the URL points to a supported YouTube video or short link."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise YouTubeError("URL YouTube không được để trống.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise YouTubeError("URL YouTube phải bắt đầu bằng http:// hoặc https://.")

    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_YOUTUBE_HOSTS:
        raise YouTubeError("Chỉ hỗ trợ liên kết từ YouTube (youtube.com hoặc youtu.be).")

    path = (parsed.path or "").strip("/")
    if host == "youtu.be":
        if not path:
            raise YouTubeError("Liên kết youtu.be thiếu mã video.")
        return cleaned

    if path == "watch":
        video_ids = parse_qs(parsed.query).get("v", [])
        if not video_ids or not video_ids[0].strip():
            raise YouTubeError("Liên kết YouTube thiếu tham số video (?v=...).")
        return cleaned

    if path.startswith("shorts/") and len(path.split("/", 1)[1].strip()) > 0:
        return cleaned

    raise YouTubeError(
        "Định dạng liên kết YouTube không hợp lệ (hỗ trợ watch?v=..., youtu.be/..., shorts/...)."
    )


def resolve_clip_window(
    start_sec: float,
    end_sec: float | None,
    video_duration: float | None,
) -> tuple[float, float, bool]:
    """Compute a bounded clip window [start, end] capped at MAX_YOUTUBE_CLIP_SEC."""
    if not math.isfinite(start_sec) or start_sec < 0:
        raise YouTubeError("Mốc bắt đầu (start_sec) phải >= 0.")

    if video_duration is not None:
        if not math.isfinite(video_duration) or video_duration <= 0:
            raise YouTubeError("Không xác định được thời lượng hợp lệ của video YouTube.")
        if start_sec >= video_duration:
            raise YouTubeError("Mốc bắt đầu vượt quá thời lượng video.")

    if end_sec is None:
        if video_duration is not None:
            if video_duration - start_sec > MAX_YOUTUBE_CLIP_SEC:
                target_end = start_sec + MAX_YOUTUBE_CLIP_SEC
                was_trimmed = True
            else:
                target_end = video_duration
                was_trimmed = False
        else:
            target_end = start_sec + MAX_YOUTUBE_CLIP_SEC
            was_trimmed = True
    else:
        if not math.isfinite(end_sec) or end_sec <= start_sec:
            raise YouTubeError("Mốc kết thúc (end_sec) phải lớn hơn mốc bắt đầu.")
        clamped_end = min(end_sec, video_duration) if video_duration is not None else end_sec
        if clamped_end <= start_sec:
            raise YouTubeError("Khoảng thời gian cắt không hợp lệ.")
        if clamped_end - start_sec > MAX_YOUTUBE_CLIP_SEC:
            target_end = start_sec + MAX_YOUTUBE_CLIP_SEC
            was_trimmed = True
        else:
            target_end = clamped_end
            was_trimmed = False

    if (target_end - start_sec) < MIN_YOUTUBE_CLIP_SEC:
        raise YouTubeError(f"Đoạn video quá ngắn (tối thiểu {MIN_YOUTUBE_CLIP_SEC:.0f} giây).")

    return round(start_sec, 3), round(target_end, 3), was_trimmed


def _resolve_yt_dlp_cmd() -> list[str]:
    """Locate yt-dlp executable in the active Python environment, PATH, or as a module."""
    venv_bin = Path(sys.executable).parent / "yt-dlp"
    if venv_bin.is_file():
        return [str(venv_bin)]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    return ["yt-dlp"]


def _resolve_js_runtime_args() -> list[str]:
    """Enable Node.js as yt-dlp's JavaScript runtime when installed locally."""
    node_path = shutil.which("node")
    if node_path:
        return ["--js-runtimes", f"node:{node_path}"]
    return []


def _resolve_cookies_args(cookies_file: Path | None) -> list[str]:
    """Validate and format optional user-supplied Netscape cookies file arguments."""
    if cookies_file is None:
        return []
    if not cookies_file.is_file():
        raise YouTubeError(f"Không tìm thấy file cookies yt-dlp tại: {cookies_file}")
    return ["--cookies", str(cookies_file)]


def _format_tool_error(tool_label: str, stderr: str) -> str:
    """Translate common YouTube rate-limit/bot-check errors into actionable Vietnamese."""
    detail = (stderr or "").strip() or "lỗi không xác định"
    if tool_label == "yt-dlp":
        lowered = detail.lower()
        if (
            "sign in to confirm" in lowered
            or "not a bot" in lowered
            or "http error 429" in lowered
            or "too many requests" in lowered
        ):
            return (
                "YouTube đang giới hạn truy cập (HTTP 429) hoặc yêu cầu xác minh không phải bot. "
                "Bạn có thể tải file audio lên ở tab \"Tải file Audio\", dán transcript ở tab \"Đoạn văn tiếng Anh\", "
                "hoặc đặt biến môi trường VOICE_EVAL_YTDLP_COOKIES_FILE trỏ tới file cookies.txt đã đăng nhập YouTube."
            )
    return f"{tool_label} thất bại: {detail}"


def _run_tool(cmd: list[str], tool_label: str) -> subprocess.CompletedProcess[str]:
    """Execute an external CLI tool and wrap errors as YouTubeError."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise YouTubeError(
            f"Không tìm thấy công cụ {tool_label}. Vui lòng chạy setup.sh hoặc cài qua Homebrew."
        ) from exc
    except subprocess.SubprocessError as exc:
        raise YouTubeError(f"Lỗi khi chạy {tool_label}: {exc}") from exc

    if result.returncode != 0:
        raise YouTubeError(_format_tool_error(tool_label, result.stderr or ""))
    return result


def _probe_wav_duration(wav_path: Path) -> float:
    """Read WAV duration via ffprobe and validate finite positive length."""
    probe_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(wav_path),
    ]
    probe_result = _run_tool(probe_cmd, "ffprobe")
    try:
        duration_sec = float((probe_result.stdout or "").strip())
    except ValueError as exc:
        raise YouTubeError("Không đọc được thời lượng audio sau khi cắt.") from exc
    if not math.isfinite(duration_sec) or duration_sec < MIN_YOUTUBE_CLIP_SEC:
        raise YouTubeError(
            f"Audio trích xuất quá ngắn ({duration_sec:.1f}s). Thời lượng tối thiểu là {MIN_YOUTUBE_CLIP_SEC:.0f} giây."
        )
    return duration_sec


def download_youtube_audio(
    url: str,
    dest_dir: Path,
    material_id: str,
    start_sec: float = 0.0,
    end_sec: float | None = None,
    cookies_file: Path | None = None,
) -> tuple[Path, float, bool, str | None]:
    """Download YouTube audio, trim to <= 180s, and convert to 16kHz mono PCM WAV."""
    validated_url = validate_youtube_url(url)
    extra_yt_args = [*_resolve_js_runtime_args(), *_resolve_cookies_args(cookies_file)]
    dest_dir.mkdir(parents=True, exist_ok=True)
    output_wav_path = dest_dir / f"{material_id}.wav"

    yt_dlp_cmd = _resolve_yt_dlp_cmd()
    meta_cmd = [
        *yt_dlp_cmd,
        *extra_yt_args,
        "--dump-single-json",
        "--no-playlist",
        "--skip-download",
        validated_url,
    ]
    meta_result = _run_tool(meta_cmd, "yt-dlp")
    try:
        metadata = json.loads(meta_result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise YouTubeError(f"Không phân tích được thông tin video từ yt-dlp: {exc}") from exc

    raw_title = metadata.get("title")
    title = raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else None

    raw_duration = metadata.get("duration")
    video_duration: float | None = None
    if isinstance(raw_duration, (int, float)) and math.isfinite(float(raw_duration)) and float(raw_duration) > 0:
        video_duration = float(raw_duration)

    clip_start, clip_end, was_trimmed = resolve_clip_window(start_sec, end_sec, video_duration)
    clip_len = clip_end - clip_start

    with tempfile.TemporaryDirectory(dir=dest_dir, prefix=f"{material_id}_tmp_") as tmpdir:
        tmp_path = Path(tmpdir)
        raw_template = str(tmp_path / "source.%(ext)s")
        dl_cmd = [
            *yt_dlp_cmd,
            *extra_yt_args,
            "-f",
            "bestaudio/best",
            "--no-playlist",
            "-o",
            raw_template,
            validated_url,
        ]
        _run_tool(dl_cmd, "yt-dlp")

        downloaded_files = [p for p in tmp_path.iterdir() if p.is_file() and not p.name.endswith(".part")]
        if not downloaded_files:
            raise YouTubeError("yt-dlp không tạo được file audio nguồn.")
        source_file = downloaded_files[0]

        ffmpeg_cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{clip_start:.3f}",
            "-i",
            str(source_file),
            "-t",
            f"{clip_len:.3f}",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(output_wav_path),
        ]
        _run_tool(ffmpeg_cmd, "ffmpeg")

    duration_sec = _probe_wav_duration(output_wav_path)
    return output_wav_path, duration_sec, was_trimmed, title
