import pytest

from app.models import WordItem
from app.services.shadowing_aligner import (
    MAX_TEXT_CHARS,
    MAX_TEXT_WORDS,
    ShadowingValidationError,
    align_shadowing_words,
    compute_shadowing_overall_score,
    segment_text_into_sentences,
    segment_words_into_sentences,
)
from app.shadowing_models import WordDiffStatus


def test_segment_text_into_sentences_bounds_and_abbreviations():
    with pytest.raises(ShadowingValidationError):
        segment_text_into_sentences("   ")
    with pytest.raises(ShadowingValidationError, match=str(MAX_TEXT_WORDS)):
        segment_text_into_sentences(" ".join(["word"] * (MAX_TEXT_WORDS + 1)))
    with pytest.raises(ShadowingValidationError, match=str(MAX_TEXT_CHARS)):
        segment_text_into_sentences("a" * (MAX_TEXT_CHARS + 1))

    sentences = segment_text_into_sentences(
        "Dr. Smith went home. Did he call Mr. Lee? Yes!"
    )
    assert sentences == ["Dr. Smith went home.", "Did he call Mr. Lee?", "Yes!"]

    # Additional common abbreviations and decimal numbers must not cause false splits
    abbr_sentences = segment_text_into_sentences(
        "Prof. Adams tested version 3.5 in the U.S. today, e.g. with Ms. Lin. It worked!"
    )
    assert abbr_sentences == [
        "Prof. Adams tested version 3.5 in the U.S. today, e.g. with Ms. Lin.",
        "It worked!",
    ]


def test_segment_words_into_sentences_punctuation_and_long_pause():
    assert segment_words_into_sentences([]) == []

    words = [
        WordItem(index=0, word="Hello", start=0.0, end=0.4, probability=0.9),
        WordItem(index=1, word="world.", start=0.5, end=0.9, probability=0.9),
        *[
            WordItem(
                index=i + 2,
                word=f"w{i}",
                start=1.0 + i * 0.2,
                end=1.15 + i * 0.2,
                probability=0.9,
            )
            for i in range(12)
        ],
        WordItem(index=14, word="afterpause", start=5.0, end=5.4, probability=0.9),
    ]
    sentences = segment_words_into_sentences(words)
    assert len(sentences) == 3
    assert sentences[0].text == "Hello world."
    assert sentences[0].start == 0.0 and sentences[0].end == 0.9
    assert sentences[2].text == "afterpause"


def test_segment_words_into_sentences_max_word_cap():
    words = [
        WordItem(
            index=i,
            word=f"word{i}",
            start=i * 0.3,
            end=i * 0.3 + 0.2,
            probability=0.95,
        )
        for i in range(30)
    ]
    sentences = segment_words_into_sentences(words)
    assert len(sentences) == 2
    assert len(sentences[0].words) == 28
    assert len(sentences[1].words) == 2


def test_align_shadowing_words_diff_types_contractions_and_wer_clamping():
    spoken = [
        WordItem(index=0, word="I", start=0.1, end=0.2, probability=0.95),
        WordItem(index=1, word="don't", start=0.25, end=0.5, probability=0.90),
        WordItem(index=2, word="um", start=0.55, end=0.7, probability=0.80),
        WordItem(index=3, word="like", start=0.75, end=1.0, probability=0.55),
        WordItem(index=4, word="apples", start=1.05, end=1.5, probability=0.91),
    ]
    diff, accuracy = align_shadowing_words("I don't really like bananas.", spoken)
    statuses = [d.status for d in diff]
    assert WordDiffStatus.correct in statuses
    assert WordDiffStatus.extra in statuses  # "um"
    assert WordDiffStatus.missed in statuses  # "really"
    assert WordDiffStatus.substituted in statuses  # "bananas" vs "apples"
    assert 0 <= accuracy <= 100

    # Heavy extra words clamp accuracy at 0 rather than negative
    noisy = [
        WordItem(index=i, word="uh", start=i * 0.2, end=i * 0.2 + 0.1, probability=0.9)
        for i in range(10)
    ]
    _, clamped_acc = align_shadowing_words("Hello", noisy)
    assert clamped_acc == 0

    # Empty reference does not divide by zero
    empty_diff, empty_acc = align_shadowing_words("   ", spoken)
    assert empty_acc == 0
    assert all(item.status == WordDiffStatus.extra for item in empty_diff)


def test_align_shadowing_words_contraction_variants_punctuation_and_numbers():
    spoken = [
        WordItem(index=0, word="I", start=0.0, end=0.2, probability=0.95),
        WordItem(index=1, word="am", start=0.2, end=0.4, probability=0.92),
        WordItem(index=2, word="three", start=0.4, end=0.7, probability=0.91),
        WordItem(index=3, word="minutes", start=0.7, end=1.0, probability=0.94),
        WordItem(index=4, word="late,", start=1.0, end=1.3, probability=0.93),
        WordItem(index=5, word="it's", start=1.3, end=1.5, probability=0.90),
        WordItem(index=6, word="fine.", start=1.5, end=1.8, probability=0.96),
    ]
    diff, accuracy = align_shadowing_words("I'm 3 minutes late; it is fine!", spoken)
    assert accuracy == 100
    assert all(d.status == WordDiffStatus.correct for d in diff)

    # Whisper-split contraction tokens ("don" + "'t") and curly apostrophes match cleanly
    split_spoken = [
        WordItem(index=0, word="I", start=0.0, end=0.1, probability=0.95),
        WordItem(index=1, word="don", start=0.1, end=0.3, probability=0.92),
        WordItem(index=2, word=" 't", start=0.3, end=0.4, probability=0.88),
        WordItem(index=3, word="know.", start=0.4, end=0.7, probability=0.96),
    ]
    diff2, acc2 = align_shadowing_words("I don’t know.", split_spoken)
    assert acc2 == 100
    assert [d.spoken_word for d in diff2] == ["I", "don't", "know"]


def test_compute_shadowing_overall_score():
    assert compute_shadowing_overall_score(88, 80, 81) == 83
    assert compute_shadowing_overall_score(120, -5, 100) == 65
