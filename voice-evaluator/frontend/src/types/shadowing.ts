import type { AcousticMetrics, FeedbackLanguage, WordItem } from './evaluation';

export type ShadowingSourceType = 'youtube' | 'text' | 'audio';

export type ShadowingMaterialStatus =
  | 'queued'
  | 'downloading'
  | 'synthesizing'
  | 'converting'
  | 'transcribing'
  | 'ready'
  | 'failed';

export type ShadowingAttemptStatus =
  | 'queued'
  | 'converting'
  | 'transcribing'
  | 'evaluating'
  | 'completed'
  | 'failed';

export type WordDiffStatus = 'correct' | 'substituted' | 'missed' | 'extra';

export type ShadowingVoiceId = 'af_heart' | 'am_michael' | 'bf_emma' | 'bm_george';

export interface ShadowingSentence {
  index: number;
  text: string;
  start: number;
  end: number;
  words?: WordItem[];
}

export interface WordDiffItem {
  ref_word: string | null;
  spoken_word: string | null;
  status: WordDiffStatus;
  start?: number | null;
  end?: number | null;
  confidence?: number | null;
}

export interface ShadowingSummary {
  overall_comment: string;
  strengths: string[];
  improvements: string[];
}

export interface ShadowingPronunciationTip {
  word: string;
  ipa: string;
  issue_type: 'mispronounced' | 'low_confidence' | 'missed';
  tip: string;
}

export interface ShadowingRhythmFeedback {
  pace_comparison: 'too_slow' | 'good' | 'too_fast';
  comment: string;
  tips: string[];
}

export interface ShadowingFeedback {
  pronunciation_score: number;
  rhythm_fluency_score: number;
  summary: ShadowingSummary;
  pronunciation_tips: ShadowingPronunciationTip[];
  rhythm_feedback: ShadowingRhythmFeedback;
}

export interface ShadowingMaterialRecord {
  id: string;
  title: string;
  source_type: ShadowingSourceType;
  source_url?: string | null;
  voice_id?: string | null;
  audio_path?: string | null;
  duration_sec: number | null;
  ref_wpm: number | null;
  was_trimmed: boolean;
  status: ShadowingMaterialStatus;
  error_message?: string | null;
  full_text: string | null;
  sentences: ShadowingSentence[];
  created_at: string;
}

export interface ShadowingMaterialListItem {
  id: string;
  title: string;
  source_type: ShadowingSourceType;
  source_url?: string | null;
  voice_id?: string | null;
  duration_sec: number | null;
  ref_wpm: number | null;
  sentence_count: number;
  attempt_count: number;
  best_score: number | null;
  was_trimmed?: boolean;
  status: ShadowingMaterialStatus;
  error_message?: string | null;
  created_at: string;
}

export interface ShadowingAttemptRecord {
  id: string;
  material_id: string;
  sentence_index: number | null;
  reference_text: string;
  ref_duration_sec: number;
  ref_wpm: number;
  audio_path?: string | null;
  duration_sec: number | null;
  status: ShadowingAttemptStatus;
  error_message?: string | null;
  feedback_language: FeedbackLanguage;
  llm_model: string;
  spoken_text: string | null;
  words?: WordItem[] | null;
  word_diff: WordDiffItem[] | null;
  metrics: AcousticMetrics | null;
  feedback: ShadowingFeedback | null;
  score_overall: number | null;
  score_accuracy: number | null;
  score_pronunciation: number | null;
  score_rhythm_fluency: number | null;
  created_at: string;
}

export interface ShadowingAttemptListItem {
  id: string;
  material_id: string;
  sentence_index: number | null;
  reference_text: string;
  duration_sec: number | null;
  status: ShadowingAttemptStatus;
  feedback_language: FeedbackLanguage;
  llm_model?: string;
  score_overall: number | null;
  score_accuracy: number | null;
  score_pronunciation: number | null;
  score_rhythm_fluency: number | null;
  created_at: string;
}

export interface CreateYouTubeMaterialPayload {
  url: string;
  start_sec?: number;
  end_sec?: number | null;
  title?: string;
}

export interface CreateTextMaterialPayload {
  text: string;
  voice_id?: string;
  title?: string;
}
