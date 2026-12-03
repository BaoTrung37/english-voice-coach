from collections import defaultdict
from difflib import SequenceMatcher
import string
from app.models import (
    EvaluationFeedback,
    LowConfidenceWord,
    PronunciationIssue,
    WordItem,
)

_PUNCTUATION_STRIP = string.punctuation + "“”‘’—–…"
_FUZZY_MATCH_THRESHOLD = 0.72


def _normalize_token(token: str) -> str:
    return token.strip().strip(_PUNCTUATION_STRIP).lower()


def find_phrase_timestamps(
    phrase: str,
    words: list[WordItem],
) -> tuple[float | None, float | None]:
    """Match a phrase against Whisper words and return (start, end) or (None, None)."""
    phrase_tokens = [norm for raw in phrase.split() if (norm := _normalize_token(raw))]
    norm_words = [(w, norm) for w in words if (norm := _normalize_token(w.word))]

    if not phrase_tokens or not norm_words:
        return (None, None)

    n = len(phrase_tokens)

    # 1. Exact contiguous token subsequence match
    for i in range(len(norm_words) - n + 1):
        if [token for _, token in norm_words[i : i + n]] == phrase_tokens:
            return (norm_words[i][0].start, norm_words[i + n - 1][0].end)

    # 2. Fuzzy sliding window across lengths [max(1, n - 1), n + 1]
    target_text = " ".join(phrase_tokens)
    min_len = max(1, n - 1)
    max_len = min(len(norm_words), n + 1)

    best_score: tuple[float, int] | None = None
    best_span: tuple[float, float] | None = None

    for win_len in range(min_len, max_len + 1):
        for i in range(len(norm_words) - win_len + 1):
            candidate_text = " ".join(token for _, token in norm_words[i : i + win_len])
            ratio = SequenceMatcher(None, target_text, candidate_text).ratio()
            if ratio < _FUZZY_MATCH_THRESHOLD:
                continue
            score = (ratio, -abs(win_len - n))
            if best_score is None or score > best_score:
                best_score = score
                best_span = (norm_words[i][0].start, norm_words[i + win_len - 1][0].end)

    return best_span if best_span is not None else (None, None)


def ground_pronunciation_issues(
    issues: list[PronunciationIssue],
    low_confidence_words: list[LowConfidenceWord],
) -> list[PronunciationIssue]:
    """Filter pronunciation issues to Whisper low-confidence words and pin ground-truth timestamps."""
    lc_by_word: dict[str, list[LowConfidenceWord]] = defaultdict(list)
    for lc in low_confidence_words:
        norm = _normalize_token(lc.word)
        if norm:
            lc_by_word[norm].append(lc)

    grounded: list[PronunciationIssue] = []
    seen: set[tuple[str, float]] = set()

    for issue in issues:
        norm = _normalize_token(issue.word)
        candidates = lc_by_word.get(norm)
        if not candidates:
            continue
        matched = min(candidates, key=lambda lc: abs(lc.start - issue.timestamp))
        key = (norm, matched.start)
        if key in seen:
            continue
        seen.add(key)
        grounded.append(
            issue.model_copy(
                update={
                    "timestamp": matched.start,
                    "confidence": matched.probability,
                }
            )
        )

    return grounded


def _attach_phrase_spans(items: list, words: list[WordItem]) -> list:
    updated = []
    for item in items:
        start_time, end_time = find_phrase_timestamps(item.original, words)
        updated.append(
            item.model_copy(update={"start_time": start_time, "end_time": end_time})
        )
    return updated


def attach_issue_timestamps(
    feedback: EvaluationFeedback,
    words: list[WordItem],
    low_confidence_words: list[LowConfidenceWord],
) -> EvaluationFeedback:
    """Attach transcript timestamps to grammar/phrasing feedback and ground pronunciation issues."""
    return feedback.model_copy(
        update={
            "grammar_issues": _attach_phrase_spans(feedback.grammar_issues, words),
            "natural_phrasings": _attach_phrase_spans(feedback.natural_phrasings, words),
            "pronunciation_issues": ground_pronunciation_issues(
                feedback.pronunciation_issues, low_confidence_words
            ),
        }
    )
