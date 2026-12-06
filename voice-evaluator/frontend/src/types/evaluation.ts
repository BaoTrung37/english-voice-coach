export type EvaluationStatus =
  | 'queued'
  | 'converting'
  | 'transcribing'
  | 'evaluating'
  | 'completed'
  | 'failed';

export type FeedbackLanguage = 'vi' | 'en';

export interface WordItem {
  index: number;
  word: string;
  start: number;
  end: number;
  probability: number;
}

export interface LongPause {
  start: number;
  end: number;
  duration: number;
}

export interface LowConfidenceWord {
  word: string;
  start: number;
  end: number;
  probability: number;
}

export interface AcousticMetrics {
  wpm: number;
  pause_count: number;
  long_pauses: LongPause[];
  speech_ratio: number;
  filler_words: Record<string, number>;
  avg_word_confidence: number;
  low_confidence_words: LowConfidenceWord[];
}

export interface ScoreBreakdown {
  pronunciation: number;
  grammar: number;
  vocabulary: number;
  fluency: number;
}

export interface EvaluationSummary {
  overall_comment: string;
  strengths: string[];
  improvements: string[];
}

export interface GrammarIssue {
  original: string;
  corrected: string;
  explanation: string;
  severity: 'minor' | 'moderate' | 'major';
  start_time?: number | null;
  end_time?: number | null;
}

export interface PronunciationIssue {
  word: string;
  timestamp: number;
  confidence: number;
  ipa: string;
  tip: string;
}

export interface NaturalPhrasing {
  original: string;
  improved: string;
  reason: string;
  start_time?: number | null;
  end_time?: number | null;
}

export interface VocabularyNote {
  phrase: string;
  type: 'good' | 'upgrade';
  suggestion: string;
  explanation: string;
}

export interface EvaluationFeedback {
  scores: ScoreBreakdown;
  summary: EvaluationSummary;
  grammar_issues: GrammarIssue[];
  pronunciation_issues: PronunciationIssue[];
  natural_phrasings: NaturalPhrasing[];
  vocabulary_notes: VocabularyNote[];
}

export interface EvaluationRecord {
  id: string;
  title: string;
  audio_filename: string;
  audio_path?: string | null;
  duration_sec: number | null;
  status: EvaluationStatus;
  error_message: string | null;
  feedback_language: FeedbackLanguage;
  whisper_model: string;
  llm_model: string;
  transcript_text: string | null;
  words: WordItem[] | null;
  metrics: AcousticMetrics | null;
  evaluation: EvaluationFeedback | null;
  score_overall: number | null;
  score_pronunciation?: number | null;
  score_grammar?: number | null;
  score_vocabulary?: number | null;
  score_fluency?: number | null;
  created_at: string;
}

export interface EvaluationListItem {
  id: string;
  title: string;
  audio_filename?: string;
  duration_sec: number | null;
  status: EvaluationStatus;
  feedback_language?: FeedbackLanguage;
  llm_model?: string;
  score_overall: number | null;
  score_pronunciation: number | null;
  score_grammar: number | null;
  score_vocabulary: number | null;
  score_fluency: number | null;
  created_at: string;
}

export interface HealthResponse {
  ffmpeg_available: boolean;
  whisper_ready: boolean;
  ollama_connected: boolean;
  ollama_models: string[];
  default_llm_model: string;
  error: string | null;
  yt_dlp_available?: boolean;
  tts_engine?: 'kokoro' | 'macos_say' | 'none';
}

export interface ReEvaluatePayload {
  feedback_language: FeedbackLanguage;
  llm_model?: string;
}
