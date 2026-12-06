from collections import Counter
import json
import re
import httpx
from pydantic import ValidationError

from app.models import AcousticMetrics, FeedbackLanguage
from app.services.ollama_service import (
    DEFAULT_NUM_CTX,
    DEFAULT_OLLAMA_TIMEOUT_SEC,
    DEFAULT_TEMPERATURE,
    OllamaResponseError,
    OllamaUnavailableError,
)
from app.shadowing_models import (
    ShadowingFeedback,
    ShadowingPronunciationTip,
    WordDiffItem,
    WordDiffStatus,
)

LOW_CONFIDENCE_THRESHOLD = 0.65
_EDGE_PUNCT_RE = re.compile(r"^[^\w]+|[^\w]+$")


def _clamp_score(value: int) -> int:
    return max(0, min(100, int(value)))


def _normalize_word(word: str | None) -> str:
    """Normalize a token for grounding comparison while preserving internal apostrophes."""
    if not word:
        return ""
    return _EDGE_PUNCT_RE.sub("", word.strip()).lower()


def _extract_error_detail(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("error"), str):
            return body["error"]
    except ValueError:
        pass
    return resp.text.strip() or f"HTTP {resp.status_code}"


def _collect_allowed_tip_words(
    word_diff: list[WordDiffItem],
    metrics: AcousticMetrics,
) -> set[str]:
    """Build normalized target words eligible for pronunciation tips."""
    allowed: set[str] = set()
    for item in word_diff:
        if item.status in (WordDiffStatus.substituted, WordDiffStatus.missed):
            ref_norm = _normalize_word(item.ref_word)
            if ref_norm:
                allowed.add(ref_norm)
        if item.confidence is not None and item.confidence < LOW_CONFIDENCE_THRESHOLD:
            for candidate in (item.ref_word, item.spoken_word):
                norm = _normalize_word(candidate)
                if norm:
                    allowed.add(norm)

    for low_word in metrics.low_confidence_words:
        if low_word.probability < LOW_CONFIDENCE_THRESHOLD:
            norm = _normalize_word(low_word.word)
            if norm:
                allowed.add(norm)

    return allowed


def _ground_pronunciation_tips(
    tips: list[ShadowingPronunciationTip],
    word_diff: list[WordDiffItem],
    metrics: AcousticMetrics,
) -> list[ShadowingPronunciationTip]:
    """Strip hallucinated tips for words spoken accurately with confidence >= 0.65."""
    allowed = _collect_allowed_tip_words(word_diff, metrics)
    return [tip for tip in tips if _normalize_word(tip.word) in allowed]


def _build_shadowing_messages(
    reference_text: str,
    spoken_text: str,
    word_diff: list[WordDiffItem],
    metrics: AcousticMetrics,
    ref_wpm: float,
    ref_duration_sec: float,
    user_duration_sec: float,
    feedback_language: FeedbackLanguage,
) -> list[dict[str, str]]:
    if feedback_language == FeedbackLanguage.vi:
        language_instruction = (
            "Write summary.overall_comment, summary.strengths, summary.improvements, "
            "pronunciation_tips[].tip, rhythm_feedback.comment, and rhythm_feedback.tips "
            "in natural, concise Vietnamese. Keep English target words (pronunciation_tips[].word) "
            "and IPA transcriptions in English/IPA."
        )
    else:
        language_instruction = (
            "Write all comments, strengths, improvements, pronunciation tips, and rhythm "
            "feedback in clear, concise English."
        )

    system_prompt = (
        "You are a practical English shadowing and pronunciation coach evaluating how accurately "
        "and naturally a learner shadowed a fixed English reference script.\n"
        "Strict rules:\n"
        "1. Return ONLY valid JSON matching the provided schema.\n"
        "2. Score pronunciation_score and rhythm_fluency_score as integers from 0 to 100.\n"
        "3. Do NOT evaluate or critique the grammar or vocabulary of the reference script; "
        "the user is repeating a provided model text.\n"
        "4. Do NOT penalize natural non-native (e.g. Vietnamese) accent features when words "
        "are clearly recognized with high confidence.\n"
        "5. For pronunciation_tips, ONLY include words that were substituted or missed in "
        "word_diff_issues or have confidence < 0.65 in word_diff_issues / low_confidence_words. "
        "Never invent tips for words spoken correctly with high confidence.\n"
        "6. Base rhythm_feedback on comparing user_wpm vs ref_wpm, user_duration_sec vs "
        "ref_duration_sec, speech_ratio, and long_pauses.\n"
        f"7. {language_instruction}"
    )

    counts = Counter(item.status.value for item in word_diff)
    diff_issues = [
        item.model_dump(exclude_none=True)
        for item in word_diff
        if item.status != WordDiffStatus.correct
        or (item.confidence is not None and item.confidence < LOW_CONFIDENCE_THRESHOLD)
    ]

    comparison_payload = {
        "pace_and_timing": {
            "ref_wpm": round(ref_wpm, 1),
            "user_wpm": metrics.wpm,
            "wpm_diff": round(metrics.wpm - ref_wpm, 1),
            "ref_duration_sec": round(ref_duration_sec, 2),
            "user_duration_sec": round(user_duration_sec, 2),
            "speech_ratio": metrics.speech_ratio,
            "pause_count": metrics.pause_count,
            "long_pauses": [pause.model_dump() for pause in metrics.long_pauses],
            "avg_word_confidence": metrics.avg_word_confidence,
        },
        "word_diff_counts": {
            "correct": counts.get(WordDiffStatus.correct.value, 0),
            "substituted": counts.get(WordDiffStatus.substituted.value, 0),
            "missed": counts.get(WordDiffStatus.missed.value, 0),
            "extra": counts.get(WordDiffStatus.extra.value, 0),
        },
        "word_diff_issues": diff_issues,
        "low_confidence_words": [
            word.model_dump() for word in metrics.low_confidence_words
        ],
    }

    user_prompt = (
        f"Feedback language: {feedback_language.value}\n\n"
        f"Reference text:\n{reference_text}\n\n"
        f"Spoken transcript:\n{spoken_text}\n\n"
        f"Shadowing comparison metrics:\n{json.dumps(comparison_payload, ensure_ascii=False, indent=2)}"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def evaluate_shadowing_attempt(
    reference_text: str,
    spoken_text: str,
    word_diff: list[WordDiffItem],
    metrics: AcousticMetrics,
    ref_wpm: float,
    ref_duration_sec: float,
    user_duration_sec: float,
    feedback_language: FeedbackLanguage,
    llm_model: str,
    base_url: str,
) -> ShadowingFeedback:
    """Evaluate shadowing pronunciation and rhythm via Ollama /api/chat with 1 schema retry."""
    clean_base = base_url.rstrip("/")
    chat_url = f"{clean_base}/api/chat"
    messages = _build_shadowing_messages(
        reference_text=reference_text,
        spoken_text=spoken_text,
        word_diff=word_diff,
        metrics=metrics,
        ref_wpm=ref_wpm,
        ref_duration_sec=ref_duration_sec,
        user_duration_sec=user_duration_sec,
        feedback_language=feedback_language,
    )
    schema = ShadowingFeedback.model_json_schema()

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
                feedback = ShadowingFeedback.model_validate_json(content)
                feedback.pronunciation_score = _clamp_score(feedback.pronunciation_score)
                feedback.rhythm_fluency_score = _clamp_score(feedback.rhythm_fluency_score)
                feedback.pronunciation_tips = _ground_pronunciation_tips(
                    feedback.pronunciation_tips,
                    word_diff,
                    metrics,
                )
                return feedback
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
