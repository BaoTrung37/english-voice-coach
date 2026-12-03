import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { ResultPage } from './ResultPage';
import * as client from '../api/client';

const mockRecord: any = {
  id: 'eval-1',
  title: 'Standup Practice',
  audio_filename: 'standup.mp3',
  duration_sec: 45,
  status: 'completed',
  feedback_language: 'vi',
  whisper_model: 'mlx-community/whisper-large-v3-turbo',
  llm_model: 'qwen2.5:14b',
  transcript_text: 'Yesterday I go to office',
  words: [
    { index: 0, word: 'Yesterday', start: 0.2, end: 0.7, probability: 0.92 },
    { index: 1, word: 'I', start: 0.8, end: 0.9, probability: 0.95 },
    { index: 2, word: 'go', start: 1.0, end: 1.3, probability: 0.91 },
    { index: 3, word: 'to', start: 1.35, end: 1.5, probability: 0.9 },
    { index: 4, word: 'office', start: 1.55, end: 2.1, probability: 0.48 },
  ],
  metrics: {
    wpm: 118,
    pause_count: 1,
    long_pauses: [{ start: 2.2, end: 3.4, duration: 1.2 }],
    speech_ratio: 0.78,
    filler_words: { um: 2 },
    avg_word_confidence: 0.83,
    low_confidence_words: [{ word: 'office', start: 1.55, end: 2.1, probability: 0.48 }],
  },
  evaluation: {
    scores: { pronunciation: 74, grammar: 75, vocabulary: 80, fluency: 75 },
    summary: { overall_comment: 'Khá ổn', strengths: ['Tự tin'], improvements: ['Thì quá khứ'] },
    grammar_issues: [
      {
        original: 'I go',
        corrected: 'I went',
        explanation: 'Quá khứ đơn',
        severity: 'moderate',
        start_time: 0.8,
        end_time: 1.3,
      },
    ],
    pronunciation_issues: [
      {
        word: 'office',
        timestamp: 1.55,
        confidence: 0.48,
        ipa: '/ˈɔːfɪs/',
        tip: 'Rõ âm /s/ cuối',
      },
    ],
    natural_phrasings: [
      {
        original: 'go to office',
        improved: 'headed into the office',
        reason: 'Tự nhiên hơn',
        start_time: 1.0,
        end_time: 2.1,
      },
    ],
    vocabulary_notes: [
      {
        phrase: 'office',
        type: 'good',
        suggestion: 'workplace',
        explanation: 'Phù hợp ngữ cảnh',
      },
    ],
  },
  score_overall: 76,
  created_at: '2026-12-03T15:00:00Z',
};

describe('ResultPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(client, 'getEvaluation').mockResolvedValue(mockRecord);
    vi.spyOn(client, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: true,
      ollama_models: ['qwen2.5:14b', 'qwen2.5:7b'],
      default_llm_model: 'qwen2.5:14b',
      error: null,
    });
  });

  it('renders scores, seeks audio on word & issue timestamp click, switches tabs, and triggers re-evaluate', async () => {
    const reEvalSpy = vi
      .spyOn(client, 'reEvaluate')
      .mockResolvedValue({ ...mockRecord, status: 'queued' });
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/evaluations/eval-1']}>
        <Routes>
          <Route path="/evaluations/:id" element={<ResultPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('76')).toBeInTheDocument();
    expect(screen.getByText(/118 WPM/i)).toBeInTheDocument();

    const audio = screen.getByTestId('result-audio-player') as HTMLAudioElement;
    audio.play = vi.fn().mockResolvedValue(undefined);

    await user.click(screen.getByRole('button', { name: /office/i }));
    expect(audio.currentTime).toBeCloseTo(1.55, 2);

    await user.click(screen.getByRole('tab', { name: /Phát âm/i }));
    expect(screen.getByText(/\/ˈɔːfɪs\//)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Diễn đạt tự nhiên/i }));
    expect(screen.getByText(/headed into the office/i)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Từ vựng/i }));
    expect(screen.getByText(/workplace/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Chấm lại/i }));
    expect(reEvalSpy).toHaveBeenCalledWith(
      'eval-1',
      expect.objectContaining({ feedback_language: 'vi' })
    );
  });
});
