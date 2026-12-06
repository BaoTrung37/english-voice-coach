from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field


class EvaluationStatus(str, Enum):
    queued = "queued"
    converting = "converting"
    transcribing = "transcribing"
    evaluating = "evaluating"
    completed = "completed"
    failed = "failed"


class FeedbackLanguage(str, Enum):
    vi = "vi"
    en = "en"


class WordItem(BaseModel):
    index: int
    word: str
    start: float
    end: float
    probability: float


class LongPause(BaseModel):
    start: float
    end: float
    duration: float


class LowConfidenceWord(BaseModel):
    word: str
    start: float
    end: float
    probability: float


class AcousticMetrics(BaseModel):
    wpm: float
    pause_count: int
    long_pauses: list[LongPause] = Field(default_factory=list)
    speech_ratio: float
    filler_words: dict[str, int] = Field(default_factory=dict)
    avg_word_confidence: float
    low_confidence_words: list[LowConfidenceWord] = Field(default_factory=list)


class ScoreBreakdown(BaseModel):
    pronunciation: int
    grammar: int
    vocabulary: int
    fluency: int


class EvaluationSummary(BaseModel):
    overall_comment: str
    strengths: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)


class GrammarIssue(BaseModel):
    original: str
    corrected: str
    explanation: str
    severity: Literal["minor", "moderate", "major"]
    start_time: float | None = None
    end_time: float | None = None


class PronunciationIssue(BaseModel):
    word: str
    timestamp: float
    confidence: float
    ipa: str
    tip: str


class NaturalPhrasing(BaseModel):
    original: str
    improved: str
    reason: str
    start_time: float | None = None
    end_time: float | None = None


class VocabularyNote(BaseModel):
    phrase: str
    type: Literal["good", "upgrade"]
    suggestion: str
    explanation: str


class EvaluationFeedback(BaseModel):
    scores: ScoreBreakdown
    summary: EvaluationSummary
    grammar_issues: list[GrammarIssue] = Field(default_factory=list)
    pronunciation_issues: list[PronunciationIssue] = Field(default_factory=list)
    natural_phrasings: list[NaturalPhrasing] = Field(default_factory=list)
    vocabulary_notes: list[VocabularyNote] = Field(default_factory=list)


class EvaluationRecord(BaseModel):
    id: str
    title: str
    audio_filename: str
    audio_path: str
    duration_sec: float | None = None
    status: EvaluationStatus
    error_message: str | None = None
    feedback_language: FeedbackLanguage
    whisper_model: str
    llm_model: str
    transcript_text: str | None = None
    words: list[WordItem] | None = None
    metrics: AcousticMetrics | None = None
    evaluation: EvaluationFeedback | None = None
    score_overall: int | None = None
    score_pronunciation: int | None = None
    score_grammar: int | None = None
    score_vocabulary: int | None = None
    score_fluency: int | None = None
    created_at: str


class EvaluationListItem(BaseModel):
    id: str
    title: str
    audio_filename: str
    duration_sec: float | None = None
    status: EvaluationStatus
    feedback_language: FeedbackLanguage
    llm_model: str
    score_overall: int | None = None
    score_pronunciation: int | None = None
    score_grammar: int | None = None
    score_vocabulary: int | None = None
    score_fluency: int | None = None
    created_at: str


class HealthResponse(BaseModel):
    ffmpeg_available: bool
    whisper_ready: bool
    ollama_connected: bool
    ollama_models: list[str] = Field(default_factory=list)
    default_llm_model: str
    yt_dlp_available: bool = False
    tts_engine: str = "none"
    error: str | None = None


class ReEvaluateRequest(BaseModel):
    feedback_language: FeedbackLanguage = FeedbackLanguage.vi
    llm_model: str | None = None
