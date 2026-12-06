import json
import httpx
import pytest

from app.models import AcousticMetrics, FeedbackLanguage, LowConfidenceWord
from app.services.ollama_service import OllamaResponseError, OllamaUnavailableError
from app.services.shadowing_ollama import evaluate_shadowing_attempt
from app.shadowing_models import WordDiffItem, WordDiffStatus


def _sample_inputs() -> tuple[list[WordDiffItem], AcousticMetrics]:
    diff = [
        WordDiffItem(
            ref_word="Right",
            spoken_word="Right",
            status=WordDiffStatus.correct,
            confidence=0.95,
        ),
        WordDiffItem(
            ref_word="spiked",
            spoken_word="spike",
            status=WordDiffStatus.substituted,
            start=0.5,
            end=0.9,
            confidence=0.51,
        ),
    ]
    metrics = AcousticMetrics(
        wpm=112.0,
        pause_count=0,
        long_pauses=[],
        speech_ratio=0.85,
        filler_words={},
        avg_word_confidence=0.73,
        low_confidence_words=[
            LowConfidenceWord(word="spiked", start=0.5, end=0.9, probability=0.51)
        ],
    )
    return diff, metrics


def test_evaluate_shadowing_grounds_tips_and_retries_once(monkeypatch):
    diff, metrics = _sample_inputs()
    payload = {
        "pronunciation_score": 82,
        "rhythm_fluency_score": 85,
        "summary": {
            "overall_comment": "Khá tốt",
            "strengths": ["Rõ ràng"],
            "improvements": ["Âm cuối"],
        },
        "pronunciation_tips": [
            {
                "word": "spiked",
                "ipa": "/spaɪkt/",
                "issue_type": "mispronounced",
                "tip": "Bật âm /kt/",
            },
            {
                "word": "Right",
                "ipa": "/raɪt/",
                "issue_type": "low_confidence",
                "tip": "Fake tip",
            },
        ],
        "rhythm_feedback": {
            "pace_comparison": "good",
            "comment": "Tốc độ khớp mẫu",
            "tips": ["Nối âm"],
        },
    }
    calls = []
    responses = [
        {"message": {"content": "invalid json"}},
        {"message": {"content": json.dumps(payload)}},
    ]

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            calls.append(json)
            return httpx.Response(
                200,
                json=responses[len(calls) - 1],
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", FakeClient)
    fb = evaluate_shadowing_attempt(
        "Right spiked",
        "Right spike",
        diff,
        metrics,
        120.0,
        1.2,
        1.3,
        FeedbackLanguage.vi,
        "qwen2.5:14b",
        "http://localhost:11434",
    )
    assert len(calls) == 2
    assert calls[0]["stream"] is False
    assert calls[0]["options"]["num_ctx"] == 8192
    assert calls[0]["options"]["temperature"] == pytest.approx(0.2)
    assert "properties" in calls[0]["format"]
    # "Right" was spoken correctly with confidence 0.95 -> stripped by grounding filter
    assert [t.word for t in fb.pronunciation_tips] == ["spiked"]


def test_evaluate_shadowing_clamps_scores_and_grounds_edge_cases(monkeypatch):
    diff = [
        WordDiffItem(
            ref_word="I",
            spoken_word="I",
            status=WordDiffStatus.correct,
            confidence=0.95,
        ),
        WordDiffItem(
            ref_word="don't",
            spoken_word="don't",
            status=WordDiffStatus.correct,
            confidence=0.58,
        ),
        WordDiffItem(
            ref_word="bananas.",
            spoken_word=None,
            status=WordDiffStatus.missed,
        ),
    ]
    metrics = AcousticMetrics(
        wpm=95.0,
        pause_count=1,
        long_pauses=[],
        speech_ratio=0.72,
        filler_words={},
        avg_word_confidence=0.76,
        low_confidence_words=[
            LowConfidenceWord(word="schedule", start=1.1, end=1.5, probability=0.49)
        ],
    )
    invalid_schema_payload = {"pronunciation_score": 80}  # missing required fields
    valid_payload = {
        "pronunciation_score": 125,
        "rhythm_fluency_score": -8,
        "summary": {
            "overall_comment": "Needs steadier pacing",
            "strengths": ["Clear opening"],
            "improvements": ["Watch missed words"],
        },
        "pronunciation_tips": [
            {
                "word": "don't",
                "ipa": "/doʊnt/",
                "issue_type": "low_confidence",
                "tip": "Articulate final /t/",
            },
            {
                "word": "bananas",
                "ipa": "/bəˈnænəz/",
                "issue_type": "missed",
                "tip": "Include the final noun clearly",
            },
            {
                "word": "schedule",
                "ipa": "/ˈskedʒuːl/",
                "issue_type": "low_confidence",
                "tip": "Clarify the /dʒ/ cluster",
            },
            {
                "word": "I",
                "ipa": "/aɪ/",
                "issue_type": "low_confidence",
                "tip": "Hallucinated tip on high-confidence word",
            },
            {
                "word": "hallucinated",
                "ipa": "/həˈluːsɪneɪtɪd/",
                "issue_type": "mispronounced",
                "tip": "Not in transcript at all",
            },
        ],
        "rhythm_feedback": {
            "pace_comparison": "too_slow",
            "comment": "Slightly slower than reference",
            "tips": ["Reduce mid-phrase hesitation"],
        },
    }
    calls = []
    responses = [
        {"message": {"content": json.dumps(invalid_schema_payload)}},
        {"message": {"content": json.dumps(valid_payload)}},
    ]

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            calls.append(json)
            return httpx.Response(
                200,
                json=responses[len(calls) - 1],
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", FakeClient)
    fb = evaluate_shadowing_attempt(
        "I don't like bananas.",
        "I don't",
        diff,
        metrics,
        130.0,
        2.0,
        2.5,
        FeedbackLanguage.en,
        "qwen2.5:14b",
        "http://localhost:11434",
    )
    assert len(calls) == 2
    assert fb.pronunciation_score == 100
    assert fb.rhythm_fluency_score == 0
    assert [t.word for t in fb.pronunciation_tips] == ["don't", "bananas", "schedule"]


def test_evaluate_shadowing_errors(monkeypatch):
    diff, metrics = _sample_inputs()
    calls = []

    class BrokenClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            calls.append(json)
            return httpx.Response(
                200,
                json={"message": {"content": "bad"}},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", BrokenClient)
    with pytest.raises(OllamaResponseError):
        evaluate_shadowing_attempt(
            "Right spiked",
            "Right spike",
            diff,
            metrics,
            120.0,
            1.2,
            1.3,
            FeedbackLanguage.en,
            "qwen2.5:14b",
            "http://localhost:11434",
        )
    assert len(calls) == 2

    class OfflineClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            raise httpx.ConnectError("refused")

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", OfflineClient)
    with pytest.raises(OllamaUnavailableError, match="localhost:11434"):
        evaluate_shadowing_attempt(
            "Right spiked",
            "Right spike",
            diff,
            metrics,
            120.0,
            1.2,
            1.3,
            FeedbackLanguage.vi,
            "qwen2.5:14b",
            "http://localhost:11434",
        )

    class TimeoutClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", TimeoutClient)
    with pytest.raises(OllamaUnavailableError, match="localhost:11434"):
        evaluate_shadowing_attempt(
            "Right spiked",
            "Right spike",
            diff,
            metrics,
            120.0,
            1.2,
            1.3,
            FeedbackLanguage.vi,
            "qwen2.5:14b",
            "http://localhost:11434",
        )

    class HttpErrorClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            return httpx.Response(
                404,
                json={"error": "model 'qwen2.5:14b' not found"},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr("app.services.shadowing_ollama.httpx.Client", HttpErrorClient)
    with pytest.raises(OllamaResponseError, match="qwen2.5:14b"):
        evaluate_shadowing_attempt(
            "Right spiked",
            "Right spike",
            diff,
            metrics,
            120.0,
            1.2,
            1.3,
            FeedbackLanguage.vi,
            "qwen2.5:14b",
            "http://localhost:11434",
        )
