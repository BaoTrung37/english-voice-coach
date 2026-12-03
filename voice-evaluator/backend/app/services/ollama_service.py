import json
import httpx
from pydantic import ValidationError

from app.models import AcousticMetrics, EvaluationFeedback, FeedbackLanguage

DEFAULT_OLLAMA_TIMEOUT_SEC = 180.0
DEFAULT_NUM_CTX = 8192
DEFAULT_TEMPERATURE = 0.2


class OllamaUnavailableError(Exception):
    """Raised when the local Ollama server cannot be reached or times out."""


class OllamaResponseError(Exception):
    """Raised when Ollama returns an error or invalid JSON after retrying."""


def _clamp_score(value: int) -> int:
    return max(0, min(100, int(value)))


def compute_overall_score(
    pronunciation: int,
    grammar: int,
    vocabulary: int,
    fluency: int,
) -> int:
    """Compute the weighted overall score (0-100) from clamped component scores."""
    p = _clamp_score(pronunciation)
    g = _clamp_score(grammar)
    v = _clamp_score(vocabulary)
    f = _clamp_score(fluency)
    return round(0.25 * p + 0.30 * g + 0.20 * v + 0.25 * f)


def check_ollama_health(
    base_url: str,
    timeout: float = 3.0,
) -> tuple[bool, list[str], str | None]:
    """Check connectivity to Ollama /api/tags and list available model names."""
    clean_base = base_url.rstrip("/")
    tags_url = f"{clean_base}/api/tags"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(tags_url, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
    except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPError, ValueError):
        return (
            False,
            [],
            f"Không kết nối được Ollama tại {clean_base}. Vui lòng bật Ollama và thử lại.",
        )

    raw_models = data.get("models", []) if isinstance(data, dict) else []
    models = [
        item["name"]
        for item in raw_models
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    ]
    return True, models, None


def _build_messages(
    transcript_text: str,
    metrics: AcousticMetrics,
    feedback_language: FeedbackLanguage,
) -> list[dict[str, str]]:
    if feedback_language == FeedbackLanguage.vi:
        language_instruction = (
            "Write all explanations, summary comments, strengths, improvements, reasons, "
            "and pronunciation tips in natural, concise Vietnamese. Keep all English quotes "
            "(grammar_issues.original, grammar_issues.corrected, natural_phrasings.original, "
            "natural_phrasings.improved, pronunciation_issues.word, vocabulary_notes.phrase, "
            "vocabulary_notes.suggestion) in English."
        )
    else:
        language_instruction = (
            "Write all comments, strengths, improvements, explanations, reasons, and "
            "pronunciation tips in clear, concise English."
        )

    system_prompt = (
        "You are a practical workplace English speaking coach evaluating a self-talk or "
        "spoken recording by an intermediate (B1-B2) learner aiming for clear professional communication.\n"
        "Strict rules:\n"
        "1. Return ONLY valid JSON matching the provided schema.\n"
        "2. Score each of pronunciation, grammar, vocabulary, and fluency on an integer 0-100 scale.\n"
        "3. Do NOT penalize natural non-native (e.g. Vietnamese) accent features when words are clearly understood.\n"
        "4. Every grammar_issues[].original and natural_phrasings[].original MUST be an exact phrase "
        "copied from transcript_text so it can be matched back to audio timestamps.\n"
        "5. For pronunciation_issues, you MUST ONLY select words from the provided low_confidence_words list "
        "and preserve their exact timestamp and confidence values; never invent words or timestamps.\n"
        f"6. {language_instruction}"
    )

    metrics_payload = {
        "wpm": metrics.wpm,
        "pause_count": metrics.pause_count,
        "long_pauses": [pause.model_dump() for pause in metrics.long_pauses],
        "speech_ratio": metrics.speech_ratio,
        "filler_words": metrics.filler_words,
        "avg_word_confidence": metrics.avg_word_confidence,
        "low_confidence_words": [
            word.model_dump() for word in metrics.low_confidence_words
        ],
    }

    user_prompt = (
        f"Feedback language: {feedback_language.value}\n\n"
        f"Transcript:\n{transcript_text}\n\n"
        f"Acoustic & fluency metrics:\n{json.dumps(metrics_payload, ensure_ascii=False, indent=2)}"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _clamp_feedback_scores(feedback: EvaluationFeedback) -> EvaluationFeedback:
    scores = feedback.scores
    scores.pronunciation = _clamp_score(scores.pronunciation)
    scores.grammar = _clamp_score(scores.grammar)
    scores.vocabulary = _clamp_score(scores.vocabulary)
    scores.fluency = _clamp_score(scores.fluency)
    return feedback


def _extract_error_detail(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("error"), str):
            return body["error"]
    except ValueError:
        pass
    return resp.text.strip() or f"HTTP {resp.status_code}"


def evaluate_speech(
    transcript_text: str,
    metrics: AcousticMetrics,
    feedback_language: FeedbackLanguage,
    llm_model: str,
    base_url: str,
) -> EvaluationFeedback:
    """Evaluate English transcript and acoustic metrics via Ollama /api/chat with 1 schema retry."""
    clean_base = base_url.rstrip("/")
    chat_url = f"{clean_base}/api/chat"
    messages = _build_messages(transcript_text, metrics, feedback_language)
    schema = EvaluationFeedback.model_json_schema()

    with httpx.Client(timeout=DEFAULT_OLLAMA_TIMEOUT_SEC) as client:
        for attempt in range(2):
            payload = {
                "model": llm_model,
                "messages": messages,
                "stream": False,
                "format": schema,
                "options": {
                    "temperature": DEFAULT_TEMPERATURE,
                    "num_ctx": DEFAULT_NUM_CTX,
                },
            }
            try:
                resp = client.post(
                    chat_url,
                    json=payload,
                    timeout=DEFAULT_OLLAMA_TIMEOUT_SEC,
                )
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                raise OllamaUnavailableError(
                    f"Không kết nối được Ollama tại {clean_base}. Vui lòng bật Ollama và thử lại."
                ) from exc
            except httpx.HTTPError as exc:
                raise OllamaResponseError(
                    f"Lỗi khi gọi Ollama tại {clean_base}: {exc}"
                ) from exc

            if resp.status_code >= 400:
                detail = _extract_error_detail(resp)
                raise OllamaResponseError(
                    f"Ollama trả về lỗi ({resp.status_code}) cho model '{llm_model}': {detail}"
                )

            content: str | None = None
            try:
                data = resp.json()
                message = data.get("message") if isinstance(data, dict) else None
                raw_content = message.get("content") if isinstance(message, dict) else None
                if not isinstance(raw_content, str) or not raw_content.strip():
                    raise ValueError("Ollama response missing message.content")
                content = raw_content
                feedback = EvaluationFeedback.model_validate_json(content)
                return _clamp_feedback_scores(feedback)
            except (ValidationError, json.JSONDecodeError, ValueError, TypeError) as exc:
                if attempt == 0:
                    if isinstance(content, str) and content.strip():
                        messages.append({"role": "assistant", "content": content})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Your previous output failed JSON schema validation ({exc}). "
                                "Please return ONLY valid JSON matching the exact required schema."
                            ),
                        }
                    )
                    continue
                raise OllamaResponseError(
                    f"Ollama trả về JSON không hợp lệ sau khi thử lại: {exc}"
                ) from exc

    raise OllamaResponseError("Ollama không trả về kết quả đánh giá hợp lệ.")
