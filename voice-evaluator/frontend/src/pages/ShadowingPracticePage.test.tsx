import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { ShadowingPracticePage } from './ShadowingPracticePage';
import * as sClient from '../api/shadowingClient';
import * as mainClient from '../api/client';

const mockMaterial: any = {
  id: 'm1',
  title: 'Tech Lead Tips',
  source_type: 'youtube',
  source_url: 'https://youtu.be/abc123',
  duration_sec: 12.0,
  ref_wpm: 128,
  was_trimmed: true,
  status: 'ready',
  full_text: 'Latency spiked right after rollout. Check the logs.',
  sentences: [
    { index: 0, text: 'Latency spiked right after rollout.', start: 0.0, end: 3.5, words: [] },
    { index: 1, text: 'Check the logs.', start: 3.6, end: 5.5, words: [] },
  ],
  created_at: '2026-12-06T10:00:00Z',
};

const mockAttempt: any = {
  id: 'att-1',
  material_id: 'm1',
  sentence_index: 0,
  reference_text: 'Latency spiked right after rollout.',
  ref_duration_sec: 3.5,
  ref_wpm: 128,
  duration_sec: 3.8,
  status: 'completed',
  feedback_language: 'vi',
  llm_model: 'qwen2.5:14b',
  spoken_text: 'Latency spike right after rollout',
  word_diff: [
    { ref_word: 'Latency', spoken_word: 'Latency', status: 'correct', confidence: 0.95 },
    {
      ref_word: 'spiked',
      spoken_word: 'spike',
      status: 'substituted',
      start: 0.8,
      end: 1.3,
      confidence: 0.52,
    },
  ],
  metrics: {
    wpm: 118,
    pause_count: 0,
    long_pauses: [],
    speech_ratio: 0.9,
    filler_words: {},
    avg_word_confidence: 0.8,
    low_confidence_words: [],
  },
  feedback: {
    pronunciation_score: 80,
    rhythm_fluency_score: 82,
    summary: {
      overall_comment: 'Khá sát mẫu',
      strengths: ['Ngắt nghỉ ổn'],
      improvements: ['Âm cuối'],
    },
    pronunciation_tips: [
      { word: 'spiked', ipa: '/spaɪkt/', issue_type: 'mispronounced', tip: 'Bật âm /kt/' },
    ],
    rhythm_feedback: {
      pace_comparison: 'good',
      comment: 'Gần bằng tốc độ mẫu',
      tips: ['Nối right after'],
    },
  },
  score_overall: 83,
  score_accuracy: 86,
  score_pronunciation: 80,
  score_rhythm_fluency: 82,
  created_at: '2026-12-06T10:05:00Z',
};

describe('ShadowingPracticePage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(sClient, 'getMaterial').mockResolvedValue(mockMaterial);
    vi.spyOn(sClient, 'listAttempts').mockResolvedValue([mockAttempt]);
    vi.spyOn(sClient, 'getAttempt').mockResolvedValue(mockAttempt);
    vi.spyOn(mainClient, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: true,
      ollama_models: ['qwen2.5:14b'],
      default_llm_model: 'qwen2.5:14b',
      error: null,
    });
  });

  it('supports sentence/full mode, blind mode, speed control, inline edit, and word-diff comparison', async () => {
    const patchSpy = vi.spyOn(sClient, 'updateSentence').mockResolvedValue({
      ...mockMaterial,
      sentences: [
        { ...mockMaterial.sentences[0], text: 'Latency spiked after rollout.' },
        mockMaterial.sentences[1],
      ],
    });
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/shadowing/m1']}>
        <Routes>
          <Route path="/shadowing/:id" element={<ShadowingPracticePage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('Tech Lead Tips')).toBeInTheDocument();
    expect(screen.getByTestId('shadowing-workspace')).toBeInTheDocument();
    const activePrompt = screen.getByTestId('active-practice-prompt');
    expect(activePrompt).toHaveTextContent('Latency spiked right after rollout.');
    expect(screen.getByRole('button', { name: /Bắt đầu thu âm/i })).toBeInTheDocument();
    expect(await screen.findByText(/83/)).toBeInTheDocument();
    expect(screen.getByText(/118 WPM/i)).toBeInTheDocument();
    expect(screen.getByText(/\/spaɪkt\//)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Nghe giọng mẫu/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Nghe giọng của bạn/i })).toBeInTheDocument();

    const refAudio = screen.getByTestId('shadowing-ref-audio') as HTMLAudioElement;
    await user.click(screen.getByRole('button', { name: '0.85x' }));
    expect(refAudio.playbackRate).toBeCloseTo(0.85, 2);

    await user.click(screen.getByRole('checkbox', { name: /Ẩn chữ/i }));
    expect(screen.getByTestId('sentence-list')).toHaveClass('blind-mode');
    expect(activePrompt).toHaveClass('blind-mode');

    await user.click(screen.getByRole('button', { name: /Sửa câu #1/i }));
    const editInput = screen.getByDisplayValue('Latency spiked right after rollout.');
    await user.clear(editInput);
    await user.type(editInput, 'Latency spiked after rollout.');
    await user.click(screen.getByRole('button', { name: /Lưu câu/i }));
    await waitFor(() =>
      expect(patchSpy).toHaveBeenCalledWith('m1', 0, 'Latency spiked after rollout.')
    );
  });

  it('switches between sentence and full mode, toggles loop, and deletes attempt', async () => {
    const deleteAttemptSpy = vi.spyOn(sClient, 'deleteAttempt').mockResolvedValue(undefined);
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/shadowing/m1']}>
        <Routes>
          <Route path="/shadowing/:id" element={<ShadowingPracticePage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText('Tech Lead Tips')).toBeInTheDocument();

    const loopBtn = screen.getByRole('button', { name: /Lặp câu/i });
    expect(loopBtn).toHaveAttribute('aria-pressed', 'false');
    await user.click(loopBtn);
    expect(loopBtn).toHaveAttribute('aria-pressed', 'true');

    await user.click(screen.getByRole('button', { name: /Luyện cả bài/i }));
    expect(screen.getByTestId('active-practice-prompt')).toHaveTextContent('Cả bài mẫu (2 câu)');
    expect(screen.getByRole('button', { name: /Nghe cả bài/i })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Xóa lần này/i }));
    await waitFor(() => expect(deleteAttemptSpy).toHaveBeenCalledWith('att-1'));
  });
});
