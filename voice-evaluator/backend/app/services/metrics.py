import re
from collections import Counter

from app.models import AcousticMetrics, LongPause, LowConfidenceWord, WordItem

_EDGE_PUNCT_RE = re.compile(r"^[^\w]+|[^\w]+$")
_SINGLE_FILLERS = {"um", "uh", "er", "ah", "like", "actually", "basically"}
_LONG_PAUSE_THRESHOLD_SEC = 1.0
_LOW_CONFIDENCE_THRESHOLD = 0.65
_SINGLE_LETTER_MIN_CONFIDENCE = 0.35
_MAX_LOW_CONFIDENCE_WORDS = 25


def _strip_edge_punctuation(word: str) -> str:
    """Strip leading and trailing punctuation while preserving internal apostrophes/hyphens."""
    return _EDGE_PUNCT_RE.sub("", word.strip())


def _count_filler_words(tokens: list[str]) -> dict[str, int]:
    """Count single-word and two-word filler occurrences in normalized lowercase tokens."""
    counts: Counter[str] = Counter()
    idx = 0
    total = len(tokens)
    while idx < total:
        if idx + 1 < total and tokens[idx] == "you" and tokens[idx + 1] == "know":
            counts["you know"] += 1
            idx += 2
            continue
        token = tokens[idx]
        if token in _SINGLE_FILLERS:
            counts[token] += 1
        idx += 1
    return dict(counts)


def compute_metrics(words: list[WordItem], duration_sec: float) -> AcousticMetrics:
    """Compute deterministic acoustic and fluency metrics from word-level timestamps."""
    cleaned_items: list[tuple[WordItem, str]] = []
    for item in words:
        cleaned = _strip_edge_punctuation(item.word)
        if cleaned:
            cleaned_items.append((item, cleaned))

    word_count = len(cleaned_items)
    if duration_sec > 0.0:
        wpm = round((word_count / duration_sec) * 60.0, 1)
        speech_duration = sum(max(0.0, item.end - item.start) for item in words)
        speech_ratio = round(min(1.0, max(0.0, speech_duration / duration_sec)), 3)
    else:
        wpm = 0.0
        speech_ratio = 0.0

    long_pauses: list[LongPause] = []
    for idx in range(len(words) - 1):
        gap = words[idx + 1].start - words[idx].end
        if gap > _LONG_PAUSE_THRESHOLD_SEC:
            long_pauses.append(
                LongPause(
                    start=round(words[idx].end, 3),
                    end=round(words[idx + 1].start, 3),
                    duration=round(gap, 3),
                )
            )

    tokens = [cleaned.lower() for _, cleaned in cleaned_items]
    filler_words = _count_filler_words(tokens)

    if cleaned_items:
        avg_word_confidence = round(
            sum(item.probability for item, _ in cleaned_items) / len(cleaned_items),
            3,
        )
    else:
        avg_word_confidence = 0.0

    low_conf_candidates: list[LowConfidenceWord] = []
    for item, cleaned in cleaned_items:
        if item.probability >= _LOW_CONFIDENCE_THRESHOLD:
            continue
        if cleaned.lower() in {"a", "i"} and item.probability >= _SINGLE_LETTER_MIN_CONFIDENCE:
            continue
        low_conf_candidates.append(
            LowConfidenceWord(
                word=cleaned,
                start=item.start,
                end=item.end,
                probability=item.probability,
            )
        )

    low_conf_candidates.sort(key=lambda w: (w.probability, w.start))
    low_confidence_words = low_conf_candidates[:_MAX_LOW_CONFIDENCE_WORDS]

    return AcousticMetrics(
        wpm=wpm,
        pause_count=len(long_pauses),
        long_pauses=long_pauses,
        speech_ratio=speech_ratio,
        filler_words=filler_words,
        avg_word_confidence=avg_word_confidence,
        low_confidence_words=low_confidence_words,
    )
