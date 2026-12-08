import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock
import wave
import pytest

from app.services.audio import AudioValidationError, convert_to_wav_and_probe
from app.services.tts_service import (
    KOKORO_VOICES,
    TTSError,
    detect_tts_engine,
    synthesize_sentences_audio,
)
from app.services.youtube_service import (
    MAX_YOUTUBE_CLIP_SEC,
    YouTubeError,
    _resolve_yt_dlp_cmd,
    download_youtube_audio,
    resolve_clip_window,
    validate_youtube_url,
)


def _write_silence_wav(path: Path, duration_sec: float = 1.0, sample_rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    nframes = int(round(duration_sec * sample_rate))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * nframes)


def test_convert_to_wav_allows_short_shadowing_clip_when_overridden(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        "app.services.audio.subprocess.run",
        lambda *a, **kw: MagicMock(returncode=0, stdout="0.9\n", stderr=""),
    )
    assert convert_to_wav_and_probe(tmp_path / "a.webm", tmp_path / "a.wav", min_duration_sec=0.8) == pytest.approx(0.9)
    with pytest.raises(AudioValidationError):
        convert_to_wav_and_probe(tmp_path / "a.webm", tmp_path / "a.wav")

    monkeypatch.setattr(
        "app.services.audio.subprocess.run",
        lambda *a, **kw: MagicMock(returncode=0, stdout="305.0\n", stderr=""),
    )
    with pytest.raises(AudioValidationError):
        convert_to_wav_and_probe(tmp_path / "a.webm", tmp_path / "a.wav", max_duration_sec=300.0)


def test_youtube_url_validation_and_trim_window():
    assert "youtube.com" in validate_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert "m.youtube.com" in validate_youtube_url("https://m.youtube.com/watch?v=dQw4w9WgXcQ")
    assert "youtu.be" in validate_youtube_url("https://youtu.be/dQw4w9WgXcQ")
    assert "shorts" in validate_youtube_url("https://youtube.com/shorts/abc123")

    for bad_url in [
        "",
        "not-a-url",
        "ftp://youtube.com/watch?v=abc",
        "https://vimeo.com/12345",
        "https://youtube.com/",
        "https://youtube.com/watch",
    ]:
        with pytest.raises(YouTubeError):
            validate_youtube_url(bad_url)

    start, end, trimmed = resolve_clip_window(start_sec=10.0, end_sec=None, video_duration=600.0)
    assert (start, end, trimmed) == (10.0, 10.0 + MAX_YOUTUBE_CLIP_SEC, True)

    start2, end2, trimmed2 = resolve_clip_window(start_sec=0.0, end_sec=90.0, video_duration=120.0)
    assert (start2, end2, trimmed2) == (0.0, 90.0, False)

    start3, end3, trimmed3 = resolve_clip_window(start_sec=5.0, end_sec=250.0, video_duration=600.0)
    assert (start3, end3, trimmed3) == (5.0, 185.0, True)

    start4, end4, trimmed4 = resolve_clip_window(start_sec=0.0, end_sec=None, video_duration=100.0)
    assert (start4, end4, trimmed4) == (0.0, 100.0, False)

    with pytest.raises(YouTubeError):
        resolve_clip_window(start_sec=120.0, end_sec=None, video_duration=100.0)
    with pytest.raises(YouTubeError):
        resolve_clip_window(start_sec=10.0, end_sec=10.0, video_duration=100.0)
    with pytest.raises(YouTubeError):
        resolve_clip_window(start_sec=10.0, end_sec=11.0, video_duration=100.0)


def test_download_youtube_audio_trims_converts_and_cleans_temp(monkeypatch, tmp_path: Path):
    recorded_cmds: list[list[str]] = []

    def fake_run(cmd, capture_output=True, text=True, check=False):
        recorded_cmds.append(cmd)
        if Path(cmd[0]).name == "yt-dlp" and "--dump-single-json" in cmd:
            return MagicMock(
                returncode=0,
                stdout=json.dumps({"title": "Standup Tips", "duration": 600.0}),
                stderr="",
            )
        if Path(cmd[0]).name == "yt-dlp":
            out_idx = cmd.index("-o") + 1
            raw_template = cmd[out_idx]
            raw_file = Path(raw_template.replace("%(ext)s", "m4a"))
            raw_file.write_bytes(b"fake-m4a")
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[0] == "ffmpeg":
            out_wav = Path(cmd[-1])
            _write_silence_wav(out_wav, duration_sec=2.5)
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[0] == "ffprobe":
            return MagicMock(returncode=0, stdout="180.0\n", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr("app.services.youtube_service.subprocess.run", fake_run)

    dest_dir = tmp_path / "materials"
    wav_path, duration, was_trimmed, title = download_youtube_audio(
        "https://youtu.be/abc123",
        dest_dir=dest_dir,
        material_id="mat-yt-1",
        start_sec=15.0,
        end_sec=None,
    )
    assert wav_path == dest_dir / "mat-yt-1.wav"
    assert wav_path.exists()
    assert duration == pytest.approx(180.0)
    assert was_trimmed is True
    assert title == "Standup Tips"
    # Only the final WAV should remain in dest_dir (temp directory cleaned up)
    assert [p.name for p in dest_dir.iterdir()] == ["mat-yt-1.wav"]
    ffmpeg_cmd = next(c for c in recorded_cmds if c[0] == "ffmpeg")
    assert "-ss" in ffmpeg_cmd and "15.000" in ffmpeg_cmd
    assert "-t" in ffmpeg_cmd and "180.000" in ffmpeg_cmd


def test_download_youtube_audio_handles_ytdlp_error(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        "app.services.youtube_service.subprocess.run",
        lambda *a, **kw: MagicMock(returncode=1, stdout="", stderr="Video unavailable"),
    )
    with pytest.raises(YouTubeError, match="yt-dlp"):
        download_youtube_audio("https://youtu.be/missing", tmp_path, "mat-err")


def test_detect_tts_engine_and_macos_say_fallback_timestamps(monkeypatch, tmp_path: Path):
    kokoro_dir = tmp_path / "kokoro"
    assert detect_tts_engine(kokoro_dir) in ("macos_say", "none")

    kokoro_dir.mkdir()
    (kokoro_dir / "kokoro-v1.0.onnx").write_bytes(b"onnx")
    (kokoro_dir / "voices-v1.0.bin").write_bytes(b"bin")
    assert detect_tts_engine(kokoro_dir) == "kokoro"

    empty_dir = tmp_path / "empty_kokoro"
    monkeypatch.setattr("app.services.tts_service.shutil.which", lambda name: "/usr/bin/say" if name == "say" else None)
    assert detect_tts_engine(empty_dir) == "macos_say"

    def fake_say(sentence: str, voice_id: str, out_wav: Path) -> None:
        _write_silence_wav(out_wav, duration_sec=1.0)

    monkeypatch.setattr("app.services.tts_service._render_macos_say_wav", fake_say)
    out_wav = tmp_path / "combined.wav"
    built, total_dur, ref_wpm = synthesize_sentences_audio(["First sentence.", "Second sentence."], "af_heart", out_wav, empty_dir)
    assert len(built) == 2
    assert built[0].start == pytest.approx(0.0)
    assert built[0].end == pytest.approx(1.0)
    assert built[1].start == pytest.approx(1.35, abs=0.02)
    assert built[1].end == pytest.approx(2.35, abs=0.02)
    assert total_dur == pytest.approx(2.35, abs=0.02)
    assert ref_wpm > 0
    assert out_wav.exists()


def test_synthesize_sentences_audio_kokoro_and_validation(monkeypatch, tmp_path: Path):
    kokoro_dir = tmp_path / "kokoro"
    kokoro_dir.mkdir()
    (kokoro_dir / "kokoro-v1.0.onnx").write_bytes(b"onnx")
    (kokoro_dir / "voices-v1.0.bin").write_bytes(b"bin")

    class FakeKokoro:
        def __init__(self, model_path: str, voices_path: str):
            self.model_path = model_path
            self.voices_path = voices_path

        def create(self, text: str, voice: str, speed: float = 1.0, lang: str = "en-us"):
            assert voice in KOKORO_VOICES
            return ([0.0] * 24000, 24000)

    fake_soundfile = SimpleNamespace(
        write=lambda path, samples, sr: Path(path).write_bytes(b"fake-kokoro-wav"),
    )
    monkeypatch.setitem(sys.modules, "kokoro_onnx", SimpleNamespace(Kokoro=FakeKokoro))
    monkeypatch.setitem(sys.modules, "soundfile", fake_soundfile)
    monkeypatch.setattr(
        "app.services.tts_service.subprocess.run",
        lambda cmd, **kw: (_write_silence_wav(Path(cmd[-1]), duration_sec=0.8), MagicMock(returncode=0, stdout="", stderr=""))[1],
    )

    out_wav = tmp_path / "kokoro_out.wav"
    built, total_dur, ref_wpm = synthesize_sentences_audio(["Hello world.", "How are you?"], "bf_emma", out_wav, kokoro_dir)
    assert len(built) == 2
    assert built[0].start == pytest.approx(0.0)
    assert built[0].end == pytest.approx(0.8)
    assert built[1].start == pytest.approx(1.15, abs=0.02)
    assert total_dur == pytest.approx(1.95, abs=0.02)
    assert ref_wpm > 0

    with pytest.raises(TTSError):
        synthesize_sentences_audio([], "af_heart", out_wav, kokoro_dir)
    with pytest.raises(TTSError):
        synthesize_sentences_audio(["Hello."], "unknown_voice", out_wav, kokoro_dir)

    monkeypatch.setattr("app.services.tts_service.shutil.which", lambda name: None)
    with pytest.raises(TTSError):
        synthesize_sentences_audio(["Hello."], "af_heart", out_wav, tmp_path / "no_kokoro")


def test_resolve_yt_dlp_cmd_prefers_venv_and_module_fallback(monkeypatch, tmp_path: Path):
    fake_bin_dir = tmp_path / "venv" / "bin"
    fake_bin_dir.mkdir(parents=True)
    fake_python = fake_bin_dir / "python"
    fake_python.write_text("")
    fake_yt_dlp = fake_bin_dir / "yt-dlp"
    fake_yt_dlp.write_text("")

    monkeypatch.setattr("app.services.youtube_service.sys.executable", str(fake_python))
    assert _resolve_yt_dlp_cmd() == [str(fake_yt_dlp)]

    fake_yt_dlp.unlink()
    monkeypatch.setattr("app.services.youtube_service.shutil.which", lambda name: "/opt/homebrew/bin/yt-dlp")
    assert _resolve_yt_dlp_cmd() == ["/opt/homebrew/bin/yt-dlp"]

    monkeypatch.setattr("app.services.youtube_service.shutil.which", lambda name: None)
    monkeypatch.setattr("app.services.youtube_service.importlib.util.find_spec", lambda name: object())
    assert _resolve_yt_dlp_cmd() == [str(fake_python), "-m", "yt_dlp"]

    monkeypatch.setattr("app.services.youtube_service.importlib.util.find_spec", lambda name: None)
    assert _resolve_yt_dlp_cmd() == ["yt-dlp"]


def test_js_runtime_and_cookies_args(monkeypatch, tmp_path: Path):
    recorded_cmds: list[list[str]] = []

    def fake_run(cmd, capture_output=True, text=True, check=False):
        recorded_cmds.append(cmd)
        if "--dump-single-json" in cmd:
            return MagicMock(returncode=0, stdout=json.dumps({"title": "Clip", "duration": 20.0}), stderr="")
        if "yt-dlp" in Path(cmd[0]).name or "yt_dlp" in cmd:
            out_idx = cmd.index("-o") + 1
            Path(cmd[out_idx].replace("%(ext)s", "m4a")).write_bytes(b"m4a")
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[0] == "ffmpeg":
            _write_silence_wav(Path(cmd[-1]), duration_sec=5.0)
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[0] == "ffprobe":
            return MagicMock(returncode=0, stdout="5.0\n", stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr("app.services.youtube_service.subprocess.run", fake_run)
    monkeypatch.setattr("app.services.youtube_service.shutil.which", lambda name: "/usr/local/bin/node" if name == "node" else None)

    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    download_youtube_audio("https://youtu.be/abc123", tmp_path / "out", "m1", cookies_file=cookies)

    yt_cmds = [c for c in recorded_cmds if "--dump-single-json" in c or "-f" in c]
    assert len(yt_cmds) == 2
    for c in yt_cmds:
        assert "--js-runtimes" in c and "node:/usr/local/bin/node" in c
        assert "--cookies" in c and str(cookies) in c

    recorded_cmds.clear()
    monkeypatch.setattr("app.services.youtube_service.shutil.which", lambda name: None)
    download_youtube_audio("https://youtu.be/abc123", tmp_path / "out_nonode", "m_nonode")
    yt_cmds_no_node = [c for c in recorded_cmds if "--dump-single-json" in c or "-f" in c]
    assert len(yt_cmds_no_node) == 2
    for c in yt_cmds_no_node:
        assert "--js-runtimes" not in c
        assert "--cookies" not in c

    with pytest.raises(YouTubeError, match="cookies"):
        download_youtube_audio("https://youtu.be/abc123", tmp_path / "out2", "m2", cookies_file=tmp_path / "missing.txt")


def test_youtube_friendly_error_on_429_and_bot_check(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        "app.services.youtube_service.subprocess.run",
        lambda *a, **kw: MagicMock(
            returncode=1,
            stdout="",
            stderr="WARNING: [youtube] HTTP Error 429: Too Many Requests\nERROR: Sign in to confirm you're not a bot.",
        ),
    )
    with pytest.raises(YouTubeError) as exc_info:
        download_youtube_audio("https://youtu.be/bot", tmp_path, "mat-bot")
    msg = str(exc_info.value)
    assert "Tải file Audio" in msg
    assert "VOICE_EVAL_YTDLP_COOKIES_FILE" in msg
