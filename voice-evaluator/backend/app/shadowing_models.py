from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field

from app.models import AcousticMetrics, FeedbackLanguage, WordItem


class ShadowingSourceType(str, Enum):
    """Supported input source types for shadowing materials."""

    youtube = "youtube"
    text = "text"
    audio = "audio"


class ShadowingMaterialStatus(str, Enum):
    """Lifecycle states for a shadowing material preparation job."""

    queued = "queued"
    downloading = "downloading"
    synthesizing = "synthesizing"
    converting = "converting"
    transcribing = "transcribing"
    ready = "ready"
    failed = "failed"


class ShadowingAttemptStatus(str, Enum):
    """Lifecycle states for a shadowing attempt evaluation job."""

    queued = "queued"
    converting = "converting"
    transcribing = "transcribing"
    evaluating = "evaluating"
    completed = "completed"
    failed = "failed"


class WordDiffStatus(str, Enum):
    """Word-level alignment outcome between reference text and spoken transcript."""

    correct = "correct"
    substituted = "substituted"
    missed = "missed"
    extra = "extra"


class ShadowingSentence(BaseModel):
    """A single reference sentence with audio time bounds and optional word timings."""

    index: int
    text: str
    start: float
    end: float
    words: list[WordItem] = Field(default_factory=list)


class WordDiffItem(BaseModel):
    """Aligned word comparison entry for shadowing accuracy and UI highlighting."""

    ref_word: str | None = None
    spoken_word: str | None = None
    status: WordDiffStatus
    start: float | None = None
    end: float | None = None
    confidence: float | None = None


class ShadowingSummary(BaseModel):
    """High-level summary of a shadowing attempt."""

    overall_comment: str
    strengths: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)


class ShadowingPronunciationTip(BaseModel):
    """Targeted pronunciation tip grounded in low-confidence or missed/substituted words."""

    word: str
    ipa: str
    issue_type: Literal["mispronounced", "low_confidence", "missed"]
    tip: str


class ShadowingRhythmFeedback(BaseModel):
    """Rhythm, pace, and connected-speech feedback compared against reference audio."""

    pace_comparison: Literal["too_slow", "good", "too_fast"]
    comment: str
    tips: list[str] = Field(default_factory=list)


class ShadowingFeedback(BaseModel):
    """Structured LLM feedback payload for a shadowing attempt."""

    pronunciation_score: int
    rhythm_fluency_score: int
    summary: ShadowingSummary
    pronunciation_tips: list[ShadowingPronunciationTip] = Field(default_factory=list)
    rhythm_feedback: ShadowingRhythmFeedback


class ShadowingMaterialRecord(BaseModel):
    """Full shadowing material record stored in SQLite and returned by detail endpoints."""

    id: str
    title: str
    source_type: ShadowingSourceType
    source_url: str | None = None
    voice_id: str | None = None
    audio_path: str
    duration_sec: float | None = None
    ref_wpm: float | None = None
    was_trimmed: bool = False
    status: ShadowingMaterialStatus
    error_message: str | None = None
    full_text: str | None = None
    sentences: list[ShadowingSentence] = Field(default_factory=list)
    created_at: str


class ShadowingMaterialListItem(BaseModel):
    """Summary shadowing material item with aggregated practice statistics."""

    id: str
    title: str
    source_type: ShadowingSourceType
    source_url: str | None = None
    voice_id: str | None = None
    duration_sec: float | None = None
    ref_wpm: float | None = None
    was_trimmed: bool = False
    status: ShadowingMaterialStatus
    error_message: str | None = None
    sentence_count: int = 0
    attempt_count: int = 0
    best_score: int | None = None
    created_at: str


class ShadowingAttemptRecord(BaseModel):
    """Full shadowing attempt record including alignment, metrics, and feedback."""

    id: str
    material_id: str
    sentence_index: int | None = None
    reference_text: str
    ref_duration_sec: float | None = None
    ref_wpm: float | None = None
    audio_path: str
    duration_sec: float | None = None
    status: ShadowingAttemptStatus
    error_message: str | None = None
    feedback_language: FeedbackLanguage
    llm_model: str
    spoken_text: str | None = None
    words: list[WordItem] | None = None
    word_diff: list[WordDiffItem] | None = None
    metrics: AcousticMetrics | None = None
    feedback: ShadowingFeedback | None = None
    score_overall: int | None = None
    score_accuracy: int | None = None
    score_pronunciation: int | None = None
    score_rhythm_fluency: int | None = None
    created_at: str


class ShadowingAttemptListItem(BaseModel):
    """Compact shadowing attempt entry for attempt history lists."""

    id: str
    material_id: str
    sentence_index: int | None = None
    reference_text: str
    duration_sec: float | None = None
    status: ShadowingAttemptStatus
    error_message: str | None = None
    feedback_language: FeedbackLanguage
    llm_model: str
    score_overall: int | None = None
    score_accuracy: int | None = None
    score_pronunciation: int | None = None
    score_rhythm_fluency: int | None = None
    created_at: str


class CreateYouTubeMaterialRequest(BaseModel):
    """Request body for creating a shadowing material from a YouTube URL."""

    url: str
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)
    title: str | None = None


class CreateTextMaterialRequest(BaseModel):
    """Request body for synthesizing a shadowing material from English text."""

    text: str
    title: str | None = None
    voice_id: str = "af_heart"


class UpdateSentenceRequest(BaseModel):
    """Request body for inline editing a reference sentence's text."""

    text: str
