from difflib import SequenceMatcher
import re

from app.models import WordItem
from app.shadowing_models import ShadowingSentence, WordDiffItem, WordDiffStatus

MAX_TEXT_WORDS = 600
MAX_TEXT_CHARS = 4000

_SENTENCE_PAUSE_GAP_SEC = 1.2
_MIN_WORDS_FOR_PAUSE_SPLIT = 12
_MAX_WORDS_PER_SENTENCE = 28

_EDGE_PUNCT_RE = re.compile(r"^[^\w]+|[^\w]+$")
_LEADING_WRAP_RE = re.compile(r"""^["'(\[“‘]+""")
_TRAILING_WRAP_RE = re.compile(r"""["')\]”’]+$""")
_DOTTED_ABBR_RE = re.compile(r"^(?:[a-z]\.){2,}$")

_ABBREVIATIONS = frozenset(
    {
        "mr.",
        "mrs.",
        "ms.",
        "dr.",
        "prof.",
        "sr.",
        "jr.",
        "st.",
        "vs.",
        "etc.",
        "e.g.",
        "i.e.",
        "u.s.",
        "u.k.",
        "a.m.",
        "p.m.",
    }
)

_FILLER_WORDS = frozenset({"um", "uh", "er", "ah", "hmm", "mm"})

_CONTRACTION_SUFFIXES = frozenset({"'t", "'m", "'re", "'ve", "'ll", "'d", "'s", "n't"})

_CONTRACTION_EXPANSIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "i'm": (("i", "am"),),
    "you're": (("you", "are"),),
    "we're": (("we", "are"),),
    "they're": (("they", "are"),),
    "he's": (("he", "is"), ("he", "has")),
    "she's": (("she", "is"), ("she", "has")),
    "it's": (("it", "is"), ("it", "has")),
    "that's": (("that", "is"), ("that", "has")),
    "there's": (("there", "is"), ("there", "has")),
    "here's": (("here", "is"), ("here", "has")),
    "what's": (("what", "is"), ("what", "has")),
    "who's": (("who", "is"), ("who", "has")),
    "where's": (("where", "is"), ("where", "has")),
    "when's": (("when", "is"), ("when", "has")),
    "how's": (("how", "is"), ("how", "has")),
    "let's": (("let", "us"),),
    "i've": (("i", "have"),),
    "you've": (("you", "have"),),
    "we've": (("we", "have"),),
    "they've": (("they", "have"),),
    "i'll": (("i", "will"),),
    "you'll": (("you", "will"),),
    "he'll": (("he", "will"),),
    "she'll": (("she", "will"),),
    "it'll": (("it", "will"),),
    "we'll": (("we", "will"),),
    "they'll": (("they", "will"),),
    "i'd": (("i", "would"), ("i", "had")),
    "you'd": (("you", "would"), ("you", "had")),
    "he'd": (("he", "would"), ("he", "had")),
    "she'd": (("she", "would"), ("she", "had")),
    "it'd": (("it", "would"), ("it", "had")),
    "we'd": (("we", "would"), ("we", "had")),
    "they'd": (("they", "would"), ("they", "had")),
    "don't": (("do", "not"),),
    "doesn't": (("does", "not"),),
    "didn't": (("did", "not"),),
    "isn't": (("is", "not"),),
    "aren't": (("are", "not"),),
    "wasn't": (("was", "not"),),
    "weren't": (("were", "not"),),
    "haven't": (("have", "not"),),
    "hasn't": (("has", "not"),),
    "hadn't": (("had", "not"),),
    "won't": (("will", "not"),),
    "wouldn't": (("would", "not"),),
    "can't": (("can", "not"),),
    "cannot": (("can", "not"),),
    "couldn't": (("could", "not"),),
    "shouldn't": (("should", "not"),),
    "mustn't": (("must", "not"),),
    "needn't": (("need", "not"),),
}

_NUMBER_WORDS: dict[str, str] = {
    "0": "zero",
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
    "10": "ten",
    "11": "eleven",
    "12": "twelve",
    "13": "thirteen",
    "14": "fourteen",
    "15": "fifteen",
    "16": "sixteen",
    "17": "seventeen",
    "18": "eighteen",
    "19": "nineteen",
    "20": "twenty",
    "30": "thirty",
    "40": "forty",
    "50": "fifty",
    "60": "sixty",
    "70": "seventy",
    "80": "eighty",
    "90": "ninety",
}


class ShadowingValidationError(Exception):
    """Raised when shadowing reference text fails length or content validation."""


def _normalize_apostrophes(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'")


def _is_sentence_terminal(token: str) -> bool:
    """Return True if a whitespace-delimited token ends a sentence."""
    core = _TRAILING_WRAP_RE.sub("", token.strip())
    if not core:
        return False
    if core.endswith(("?", "!")):
        return True
    if not core.endswith("."):
        return False
    bare = _LEADING_WRAP_RE.sub("", core).lower()
    if bare in _ABBREVIATIONS or _DOTTED_ABBR_RE.fullmatch(bare):
        return False
    return True


def segment_text_into_sentences(text: str) -> list[str]:
    """Validate reference text limits and split it into clean sentences."""
    cleaned = re.sub(r"\s+", " ", text.strip())
    if not cleaned:
        raise ShadowingValidationError("Văn bản bài mẫu không được để trống.")
    if len(cleaned) > MAX_TEXT_CHARS:
        raise ShadowingValidationError(
            f"Văn bản vượt quá giới hạn {MAX_TEXT_CHARS} ký tự."
        )
    words = cleaned.split(" ")
    if len(words) > MAX_TEXT_WORDS:
        raise ShadowingValidationError(
            f"Văn bản vượt quá giới hạn {MAX_TEXT_WORDS} từ."
        )

    sentences: list[str] = []
    current: list[str] = []
    for token in words:
        current.append(token)
        if _is_sentence_terminal(token):
            sentences.append(" ".join(current))
            current = []

    if current:
        sentences.append(" ".join(current))

    return sentences


def segment_words_into_sentences(words: list[WordItem]) -> list[ShadowingSentence]:
    """Group Whisper word items into sentences by punctuation, pause gap, or max length."""
    if not words:
        return []

    sentences: list[ShadowingSentence] = []
    current: list[WordItem] = []

    for idx, word in enumerate(words):
        current.append(word)
        token_text = word.word.strip()

        should_split = _is_sentence_terminal(token_text)
        if not should_split and len(current) >= _MAX_WORDS_PER_SENTENCE:
            should_split = True
        if not should_split and idx + 1 < len(words):
            gap = words[idx + 1].start - word.end
            if gap > _SENTENCE_PAUSE_GAP_SEC and len(current) >= _MIN_WORDS_FOR_PAUSE_SPLIT:
                should_split = True

        if should_split or idx == len(words) - 1:
            text = " ".join(w.word.strip() for w in current if w.word.strip())
            start = round(current[0].start, 3)
            end = round(max(current[-1].end, current[0].start), 3)
            sentences.append(
                ShadowingSentence(
                    index=len(sentences),
                    text=text,
                    start=start,
                    end=end,
                    words=list(current),
                )
            )
            current = []

    return sentences


def _display_token(raw: str) -> str:
    normalized = _normalize_apostrophes(raw.strip())
    return _EDGE_PUNCT_RE.sub("", normalized)


def _canonical_token(raw: str) -> str:
    token = _display_token(raw).lower()
    return _NUMBER_WORDS.get(token, token)


def _merge_spoken_contractions(spoken_words: list[WordItem]) -> list[WordItem]:
    """Rejoin contraction fragments (e.g. 'don' + \"'t\") split across Whisper tokens."""
    merged: list[WordItem] = []
    for item in spoken_words:
        raw_stripped = _normalize_apostrophes(item.word.strip())
        suffix_check = _TRAILING_WRAP_RE.sub("", raw_stripped).lower()
        if merged and suffix_check in _CONTRACTION_SUFFIXES:
            prev = merged[-1]
            merged[-1] = prev.model_copy(
                update={
                    "word": f"{prev.word.rstrip()}{raw_stripped}",
                    "end": max(prev.end, item.end),
                    "probability": min(prev.probability, item.probability),
                }
            )
            continue
        merged.append(item)
    return merged


def _is_contraction_match(single: str, pair: tuple[str, str]) -> bool:
    return pair in _CONTRACTION_EXPANSIONS.get(single, ())


def _make_spoken_diff(
    ref_word: str | None,
    spoken_items: list[WordItem],
    spoken_texts: list[str],
    status: WordDiffStatus,
) -> WordDiffItem:
    return WordDiffItem(
        ref_word=ref_word,
        spoken_word=" ".join(spoken_texts),
        status=status,
        start=round(spoken_items[0].start, 3),
        end=round(spoken_items[-1].end, 3),
        confidence=round(min(w.probability for w in spoken_items), 3),
    )


def _align_replace_block(
    ref_disp: list[str],
    ref_norms: list[str],
    spoken_disp: list[str],
    spoken_norms: list[str],
    spoken_items: list[WordItem],
    i1: int,
    i2: int,
    j1: int,
    j2: int,
) -> list[WordDiffItem]:
    """Align a mismatched span while handling filler insertions and contraction equivalence."""
    items: list[WordDiffItem] = []
    ref_norm_set = set(ref_norms[i1:i2])
    ri, si = i1, j1

    while ri < i2 or si < j2:
        if si < j2 and spoken_norms[si] in _FILLER_WORDS and spoken_norms[si] not in ref_norm_set:
            items.append(
                _make_spoken_diff(None, [spoken_items[si]], [spoken_disp[si]], WordDiffStatus.extra)
            )
            si += 1
            continue

        if (
            ri < i2
            and si + 1 < j2
            and _is_contraction_match(ref_norms[ri], (spoken_norms[si], spoken_norms[si + 1]))
        ):
            items.append(
                _make_spoken_diff(
                    ref_disp[ri],
                    [spoken_items[si], spoken_items[si + 1]],
                    [spoken_disp[si], spoken_disp[si + 1]],
                    WordDiffStatus.correct,
                )
            )
            ri += 1
            si += 2
            continue

        if (
            ri + 1 < i2
            and si < j2
            and _is_contraction_match(spoken_norms[si], (ref_norms[ri], ref_norms[ri + 1]))
        ):
            items.append(
                _make_spoken_diff(
                    f"{ref_disp[ri]} {ref_disp[ri + 1]}",
                    [spoken_items[si]],
                    [spoken_disp[si]],
                    WordDiffStatus.correct,
                )
            )
            ri += 2
            si += 1
            continue

        if ri < i2 and si < j2:
            items.append(
                _make_spoken_diff(
                    ref_disp[ri],
                    [spoken_items[si]],
                    [spoken_disp[si]],
                    WordDiffStatus.substituted,
                )
            )
            ri += 1
            si += 1
            continue

        if ri < i2:
            items.append(
                WordDiffItem(
                    ref_word=ref_disp[ri],
                    spoken_word=None,
                    status=WordDiffStatus.missed,
                )
            )
            ri += 1
            continue

        items.append(
            _make_spoken_diff(None, [spoken_items[si]], [spoken_disp[si]], WordDiffStatus.extra)
        )
        si += 1

    return items


def align_shadowing_words(
    reference_text: str,
    spoken_words: list[WordItem],
) -> tuple[list[WordDiffItem], int]:
    """Align spoken Whisper words against reference text and compute deterministic WER accuracy."""
    ref_disp: list[str] = []
    ref_norms: list[str] = []
    for raw in reference_text.split():
        disp = _display_token(raw)
        norm = _canonical_token(raw)
        if disp and norm:
            ref_disp.append(disp)
            ref_norms.append(norm)

    spoken_items: list[WordItem] = []
    spoken_disp: list[str] = []
    spoken_norms: list[str] = []
    for item in _merge_spoken_contractions(spoken_words):
        disp = _display_token(item.word)
        norm = _canonical_token(item.word)
        if disp and norm:
            spoken_items.append(item)
            spoken_disp.append(disp)
            spoken_norms.append(norm)

    if not ref_norms:
        extra_items = [
            _make_spoken_diff(None, [item], [disp], WordDiffStatus.extra)
            for item, disp in zip(spoken_items, spoken_disp)
        ]
        return extra_items, 0

    matcher = SequenceMatcher(None, ref_norms, spoken_norms, autojunk=False)
    diff: list[WordDiffItem] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for r_idx, s_idx in zip(range(i1, i2), range(j1, j2)):
                diff.append(
                    _make_spoken_diff(
                        ref_disp[r_idx],
                        [spoken_items[s_idx]],
                        [spoken_disp[s_idx]],
                        WordDiffStatus.correct,
                    )
                )
        elif tag == "delete":
            for r_idx in range(i1, i2):
                diff.append(
                    WordDiffItem(
                        ref_word=ref_disp[r_idx],
                        spoken_word=None,
                        status=WordDiffStatus.missed,
                    )
                )
        elif tag == "insert":
            for s_idx in range(j1, j2):
                diff.append(
                    _make_spoken_diff(
                        None,
                        [spoken_items[s_idx]],
                        [spoken_disp[s_idx]],
                        WordDiffStatus.extra,
                    )
                )
        elif tag == "replace":
            diff.extend(
                _align_replace_block(
                    ref_disp,
                    ref_norms,
                    spoken_disp,
                    spoken_norms,
                    spoken_items,
                    i1,
                    i2,
                    j1,
                    j2,
                )
            )

    errors = sum(1 for item in diff if item.status != WordDiffStatus.correct)
    wer = errors / max(1, len(ref_norms))
    accuracy = round(max(0.0, min(1.0, 1.0 - wer)) * 100)
    return diff, accuracy


def compute_shadowing_overall_score(
    accuracy: int,
    pronunciation: int,
    rhythm_fluency: int,
) -> int:
    """Compute weighted shadowing overall score (40% accuracy, 35% pronunciation, 25% rhythm)."""
    a = max(0, min(100, accuracy))
    p = max(0, min(100, pronunciation))
    r = max(0, min(100, rhythm_fluency))
    return round(0.40 * a + 0.35 * p + 0.25 * r)
