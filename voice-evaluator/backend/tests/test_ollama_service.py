import json
import httpx
import pytest
from app.models import AcousticMetrics, FeedbackLanguage, LowConfidenceWord
from app.services.ollama_service import (
    OllamaResponseError,
    OllamaUnavailableError,
    check_ollama_health,
    compute_overall_score,
    evaluate_speech,
)


def _sample_metrics() -> AcousticMetrics:
    return AcousticMetrics(
        wpm=118.0,
        pause_count=1,
        long_pauses=[],
        speech_ratio=0.78,
        filler_words={"um": 2},
        avg_word_confidence=0.84,
        low_confidence_words=[
            LowConfidenceWord(word="schedule", start=2.1, end=2.6, probability=0.51)
        ],
    )


def _valid_payload() -> dict:
    return {
        "scores": {"pronunciation": 74, "grammar": 75, "vocabulary": 80, "fluency": 75},
        "summary": {
            "overall_comment": "Khá tốt",
            "strengths": ["Rõ ý"],
            "improvements": ["Thì quá khứ"],
        },
        "grammar_issues": [
            {
                "original": "I go",
                "corrected": "I went",
                "explanation": "Quá khứ",
                "severity": "moderate",
            }
        ],
        "pronunciation_issues": [
            {
                "word": "schedule",
                "timestamp": 2.1,
                "confidence": 0.51,
                "ipa": "/ˈskedʒuːl/",
                "tip": "Đọc rõ âm /dʒ/",
            }
        ],
        "natural_phrasings": [],
        "vocabulary_notes": [],
    }


def test_compute_overall_score_weights_and_clamping():
    assert compute_overall_score(74, 75, 80, 75) == 76
    assert compute_overall_score(120, -10, 100, 100) == 70


def test_check_ollama_health_success_and_offline(monkeypatch):
    class FakeHealthyClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, timeout=None):
            return httpx.Response(
                200,
                json={"models": [{"name": "qwen2.5:14b"}, {"name": "qwen2.5:7b"}]},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeHealthyClient)
    connected, models, err = check_ollama_health("http://localhost:11434")
    assert connected is True
    assert models == ["qwen2.5:14b", "qwen2.5:7b"]
    assert err is None

    class FakeOfflineClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, timeout=None):
            raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeOfflineClient)
    connected, models, err = check_ollama_health("http://localhost:11434")
    assert connected is False
    assert models == []
    assert err is not None and "localhost:11434" in err


def test_evaluate_speech_retries_once_on_bad_json_and_sends_num_ctx(monkeypatch):
    calls = []
    responses = [
        {"message": {"content": "{not valid json"}},
        {"message": {"content": json.dumps(_valid_payload())}},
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
            payload = responses[len(calls) - 1]
            return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeClient)
    fb = evaluate_speech(
        "Yesterday I go to work.",
        _sample_metrics(),
        FeedbackLanguage.vi,
        "qwen2.5:14b",
        "http://localhost:11434",
    )
    assert len(calls) == 2
    assert calls[0]["stream"] is False
    assert calls[0]["options"]["num_ctx"] == 8192
    assert calls[0]["options"]["temperature"] == pytest.approx(0.2)
    assert "properties" in calls[0]["format"]
    assert fb.scores.grammar == 75


def test_evaluate_speech_retries_once_on_schema_validation_error_and_clamps_scores(monkeypatch):
    calls = []
    invalid_schema_payload = {"scores": {"pronunciation": 70}}  # missing required fields
    valid_out_of_range = _valid_payload()
    valid_out_of_range["scores"]["vocabulary"] = 115
    valid_out_of_range["scores"]["fluency"] = -5
    responses = [
        {"message": {"content": json.dumps(invalid_schema_payload)}},
        {"message": {"content": json.dumps(valid_out_of_range)}},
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
            payload = responses[len(calls) - 1]
            return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeClient)
    fb = evaluate_speech(
        "Yesterday I go to work.",
        _sample_metrics(),
        FeedbackLanguage.en,
        "qwen2.5:14b",
        "http://localhost:11434",
    )
    assert len(calls) == 2
    assert fb.scores.vocabulary == 100
    assert fb.scores.fluency == 0


def test_evaluate_speech_raises_after_second_bad_json(monkeypatch):
    calls = []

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
                json={"message": {"content": "broken"}},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeClient)
    with pytest.raises(OllamaResponseError):
        evaluate_speech(
            "Hello",
            _sample_metrics(),
            FeedbackLanguage.en,
            "qwen2.5:14b",
            "http://localhost:11434",
        )
    assert len(calls) == 2


def test_evaluate_speech_connection_and_timeout_error(monkeypatch):
    class FakeConnectErrorClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeConnectErrorClient)
    with pytest.raises(OllamaUnavailableError, match="localhost:11434"):
        evaluate_speech(
            "Hello",
            _sample_metrics(),
            FeedbackLanguage.vi,
            "qwen2.5:14b",
            "http://localhost:11434",
        )

    class FakeTimeoutClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            raise httpx.ReadTimeout("Timed out")

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeTimeoutClient)
    with pytest.raises(OllamaUnavailableError, match="localhost:11434"):
        evaluate_speech(
            "Hello",
            _sample_metrics(),
            FeedbackLanguage.vi,
            "qwen2.5:14b",
            "http://localhost:11434",
        )


def test_evaluate_speech_http_error_status(monkeypatch):
    class FakeNotFoundClient:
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

    monkeypatch.setattr("app.services.ollama_service.httpx.Client", FakeNotFoundClient)
    with pytest.raises(OllamaResponseError, match="qwen2.5:14b"):
        evaluate_speech(
            "Hello",
            _sample_metrics(),
            FeedbackLanguage.vi,
            "qwen2.5:14b",
            "http://localhost:11434",
        )
