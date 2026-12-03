from pathlib import Path
import sys
import types
import pytest
from app.models import (
    EvaluationFeedback,
    EvaluationSummary,
    GrammarIssue,
    LowConfidenceWord,
    NaturalPhrasing,
    PronunciationIssue,
    ScoreBreakdown,
    WordItem,
)
from app.services.matcher import (
    attach_issue_timestamps,
    find_phrase_timestamps,
    ground_pronunciation_issues,
)
from app.services.whisper_service import EmptyTranscriptError, TranscriptResult, transcribe_audio


def test_transcribe_audio_empty_raises(monkeypatch, tmp_path: Path):
    fake_mlx = types.SimpleNamespace(
        transcribe=lambda path, path_or_hf_repo, language, word_timestamps: {"text": "   ", "segments": []}
    )
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake_mlx)
    with pytest.raises(EmptyTranscriptError):
        transcribe_audio(tmp_path / "silent.wav", "mlx-community/whisper-large-v3-turbo")


def test_transcribe_audio_normalizes_words_and_indices(monkeypatch, tmp_path: Path):
    captured = {}

    def fake_transcribe(path, path_or_hf_repo, language, word_timestamps):
        captured["args"] = (path, path_or_hf_repo, language, word_timestamps)
        return {
            "text": "  Hello world. Today is good.  ",
            "segments": [
                {
                    "words": [
                        {"word": " Hello", "start": 0.1, "end": 0.4, "probability": 0.95},
                        {"word": "   ", "start": 0.4, "end": 0.45, "probability": 0.5},
                        {"word": " world.", "start": 0.5, "end": 0.9, "probability": 0.88},
                    ]
                },
                {
                    "words": [
                        {"word": " Today", "start": 1.2, "end": 1.6, "probability": 0.91},
                        {"word": " is", "start": 1.65, "end": 1.8, "probability": 0.97},
                        {"word": " good.", "start": 1.85, "end": 2.2, "probability": 0.93},
                    ]
                },
            ],
        }

    fake_mlx = types.SimpleNamespace(transcribe=fake_transcribe)
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake_mlx)

    wav = tmp_path / "sample.wav"
    result = transcribe_audio(wav, "mlx-community/whisper-large-v3-turbo")

    assert isinstance(result, TranscriptResult)
    assert captured["args"] == (str(wav), "mlx-community/whisper-large-v3-turbo", "en", True)
    assert result.text == "Hello world. Today is good."
    assert [w.index for w in result.words] == [0, 1, 2, 3, 4]
    assert [w.word for w in result.words] == ["Hello", "world.", "Today", "is", "good."]
    assert result.words[1].probability == 0.88


def test_find_phrase_timestamps_exact_and_fuzzy():
    words = [
        WordItem(index=0, word="Yesterday,", start=1.0, end=1.4, probability=0.9),
        WordItem(index=1, word="I", start=1.45, end=1.55, probability=0.95),
        WordItem(index=2, word="go", start=1.6, end=1.8, probability=0.9),
        WordItem(index=3, word="to", start=1.85, end=1.95, probability=0.9),
        WordItem(index=4, word="office.", start=2.0, end=2.4, probability=0.9),
    ]
    assert find_phrase_timestamps("I go to", words) == (1.45, 1.95)
    # Fuzzy match (minor inflection/punctuation difference)
    assert find_phrase_timestamps("I went to office", words) == (1.45, 2.4)
    assert find_phrase_timestamps("completely unrelated text", words) == (None, None)
    assert find_phrase_timestamps("", words) == (None, None)
    assert find_phrase_timestamps("I go", []) == (None, None)


def test_ground_pronunciation_issues_drops_hallucinations_and_pins_whisper_data():
    low_conf = [
        LowConfidenceWord(word="architecture", start=4.2, end=4.8, probability=0.41)
    ]
    llm_issues = [
        PronunciationIssue(
            word="Architecture",
            timestamp=99.0,
            confidence=0.99,
            ipa="/ˈɑːrkɪtektʃər/",
            tip="Stress first syllable",
        ),
        PronunciationIssue(
            word="hallucinated",
            timestamp=12.0,
            confidence=0.10,
            ipa="/x/",
            tip="Fake",
        ),
    ]
    grounded = ground_pronunciation_issues(llm_issues, low_conf)
    assert len(grounded) == 1
    assert grounded[0].timestamp == 4.2
    assert grounded[0].confidence == 0.41


def test_ground_pronunciation_issues_dedupes_and_picks_closest_occurrence():
    low_conf = [
        LowConfidenceWord(word="schedule", start=1.2, end=1.7, probability=0.52),
        LowConfidenceWord(word="schedule", start=8.5, end=9.0, probability=0.39),
    ]
    llm_issues = [
        PronunciationIssue(
            word="schedule,",
            timestamp=8.4,
            confidence=0.9,
            ipa="/ˈskedʒuːl/",
            tip="Pronounce /dʒ/",
        ),
        PronunciationIssue(
            word="Schedule",
            timestamp=8.6,
            confidence=0.9,
            ipa="/ˈskedʒuːl/",
            tip="Duplicate entry",
        ),
    ]
    grounded = ground_pronunciation_issues(llm_issues, low_conf)
    assert len(grounded) == 1
    assert grounded[0].timestamp == 8.5
    assert grounded[0].confidence == 0.39


def test_attach_issue_timestamps_updates_grammar_and_natural_phrasings():
    words = [
        WordItem(index=0, word="We", start=0.2, end=0.4, probability=0.95),
        WordItem(index=1, word="discuss", start=0.5, end=0.9, probability=0.85),
        WordItem(index=2, word="about", start=0.95, end=1.2, probability=0.88),
        WordItem(index=3, word="plan", start=1.25, end=1.6, probability=0.92),
    ]
    feedback = EvaluationFeedback(
        scores=ScoreBreakdown(pronunciation=80, grammar=75, vocabulary=80, fluency=80),
        summary=EvaluationSummary(overall_comment="Ok", strengths=["Clear"], improvements=["Preposition"]),
        grammar_issues=[
            GrammarIssue(
                original="discuss about plan",
                corrected="discuss the plan",
                explanation="No about",
                severity="moderate",
            )
        ],
        pronunciation_issues=[
            PronunciationIssue(word="fakeword", timestamp=1.0, confidence=0.5, ipa="/f/", tip="Fake")
        ],
        natural_phrasings=[
            NaturalPhrasing(original="discuss about plan", improved="go over the plan", reason="More natural")
        ],
        vocabulary_notes=[],
    )
    updated = attach_issue_timestamps(feedback, words, low_confidence_words=[])
    assert updated.grammar_issues[0].start_time == 0.5
    assert updated.grammar_issues[0].end_time == 1.6
    assert updated.natural_phrasings[0].start_time == 0.5
    assert updated.natural_phrasings[0].end_time == 1.6
    assert updated.pronunciation_issues == []
