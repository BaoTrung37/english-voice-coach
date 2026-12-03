from pathlib import Path
from unittest.mock import MagicMock
import pytest

from app.models import WordItem
from app.services.audio import (
    AudioValidationError,
    MAX_FILE_SIZE_BYTES,
    convert_to_wav_and_probe,
    validate_upload_metadata,
)
from app.services.metrics import compute_metrics


def test_validate_upload_metadata():
    assert validate_upload_metadata("voice.M4A", 1024) == ".m4a"
    assert validate_upload_metadata("recording.webm", 512) == ".webm"
    assert validate_upload_metadata("clip.MP3", MAX_FILE_SIZE_BYTES) == ".mp3"

    with pytest.raises(AudioValidationError):
        validate_upload_metadata("notes.txt", 100)
    with pytest.raises(AudioValidationError):
        validate_upload_metadata("no_extension", 100)
    with pytest.raises(AudioValidationError):
        validate_upload_metadata("empty.wav", 0)
    with pytest.raises(AudioValidationError):
        validate_upload_metadata("big.mp3", MAX_FILE_SIZE_BYTES + 1)


def test_convert_to_wav_and_probe_duration_bounds(monkeypatch, tmp_path: Path):
    def fake_run(cmd, capture_output, text, check):
        return MagicMock(returncode=0, stdout="1.5\n", stderr="")

    monkeypatch.setattr("app.services.audio.subprocess.run", fake_run)
    with pytest.raises(AudioValidationError, match="2 giây"):
        convert_to_wav_and_probe(tmp_path / "in.webm", tmp_path / "out.wav")

    def fake_run_too_long(cmd, capture_output, text, check):
        return MagicMock(returncode=0, stdout="905.0\n", stderr="")

    monkeypatch.setattr("app.services.audio.subprocess.run", fake_run_too_long)
    with pytest.raises(AudioValidationError, match="15 phút"):
        convert_to_wav_and_probe(tmp_path / "in.webm", tmp_path / "out.wav")


def test_convert_to_wav_and_probe_success_and_command_args(monkeypatch, tmp_path: Path):
    recorded_cmds: list[list[str]] = []

    def fake_run(cmd, capture_output, text, check):
        recorded_cmds.append(cmd)
        if cmd[0] == "ffprobe":
            return MagicMock(returncode=0, stdout="12.34\n", stderr="")
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("app.services.audio.subprocess.run", fake_run)
    in_path = tmp_path / "input.webm"
    out_path = tmp_path / "nested" / "output.wav"
    duration = convert_to_wav_and_probe(in_path, out_path)

    assert duration == pytest.approx(12.34)
    assert len(recorded_cmds) == 2
    assert recorded_cmds[0][0] == "ffmpeg"
    assert "-ar" in recorded_cmds[0] and "16000" in recorded_cmds[0]
    assert "-ac" in recorded_cmds[0] and "1" in recorded_cmds[0]
    assert "pcm_s16le" in recorded_cmds[0]
    assert recorded_cmds[1][0] == "ffprobe"


def test_convert_to_wav_and_probe_ffmpeg_failure(monkeypatch, tmp_path: Path):
    def fake_run_fail(cmd, capture_output, text, check):
        return MagicMock(returncode=1, stdout="", stderr="Invalid data found")

    monkeypatch.setattr("app.services.audio.subprocess.run", fake_run_fail)
    with pytest.raises(AudioValidationError, match="ffmpeg"):
        convert_to_wav_and_probe(tmp_path / "bad.mp3", tmp_path / "out.wav")


def test_compute_metrics_wpm_pauses_fillers_and_low_confidence():
    words = [
        WordItem(index=0, word="Um,", start=0.5, end=0.8, probability=0.90),
        WordItem(index=1, word="I", start=0.9, end=1.0, probability=0.45),
        WordItem(index=2, word="went", start=1.1, end=1.4, probability=0.92),
        WordItem(index=3, word="you", start=2.7, end=2.9, probability=0.88),
        WordItem(index=4, word="know,", start=2.95, end=3.2, probability=0.85),
        WordItem(index=5, word="yesterday.", start=3.3, end=3.9, probability=0.42),
    ]
    metrics = compute_metrics(words, duration_sec=6.0)
    assert metrics.wpm == pytest.approx(60.0, abs=0.5)
    assert metrics.pause_count == 1
    assert len(metrics.long_pauses) == 1
    assert metrics.long_pauses[0].duration == pytest.approx(1.3, abs=0.05)
    assert metrics.filler_words.get("um") == 1
    assert metrics.filler_words.get("you know") == 1
    # "I" (single letter with prob 0.45 >= 0.35) is skipped; "yesterday." (0.42 < 0.65) is kept
    assert [w.word for w in metrics.low_confidence_words] == ["yesterday"]
    assert 0.0 < metrics.speech_ratio <= 1.0
    assert metrics.avg_word_confidence == pytest.approx((0.90 + 0.45 + 0.92 + 0.88 + 0.85 + 0.42) / 6, abs=0.01)


def test_compute_metrics_caps_low_confidence_and_ignores_punctuation():
    words = [
        WordItem(index=0, word="...", start=0.1, end=0.2, probability=0.10),
        WordItem(index=1, word="a", start=0.2, end=0.3, probability=0.20),
    ] + [
        WordItem(index=i + 2, word=f"word{i}", start=0.4 + i * 0.2, end=0.5 + i * 0.2, probability=0.60 - i * 0.01)
        for i in range(30)
    ]

    metrics = compute_metrics(words, duration_sec=10.0)
    # 31 real words ("..." ignored): "a" at 0.20 (< 0.35) + 30 word_i
    assert metrics.wpm == pytest.approx(186.0, abs=0.5)
    assert len(metrics.low_confidence_words) == 25
    # Sorted by ascending probability, lowest ("a" with 0.20) first
    assert metrics.low_confidence_words[0].word == "a"
    assert metrics.low_confidence_words[0].probability == pytest.approx(0.20)
    assert metrics.low_confidence_words == sorted(metrics.low_confidence_words, key=lambda x: x.probability)
