import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { HomePage } from './HomePage';
import * as client from '../api/client';

describe('HomePage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('shows offline warning when Ollama is disconnected and rejects >50MB file', async () => {
    vi.spyOn(client, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: false,
      ollama_models: [],
      default_llm_model: 'qwen2.5:14b',
      error: 'Chưa kết nối được Ollama tại localhost:11434',
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/localhost:11434/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Tải file ghi âm/i }));

    const bigFile = new File([new Uint8Array(10)], 'huge.mp3', { type: 'audio/mpeg' });
    Object.defineProperty(bigFile, 'size', { value: 51 * 1024 * 1024 });
    const input = screen.getByTestId('audio-file-input');
    await user.upload(input, bigFile);

    expect(await screen.findByText(/50 MB/i)).toBeInTheDocument();
  });

  it('submits file and polls 3-step progress until completed', async () => {
    vi.spyOn(client, 'getHealth').mockResolvedValue({
      ffmpeg_available: true,
      whisper_ready: true,
      ollama_connected: true,
      ollama_models: ['qwen2.5:14b'],
      default_llm_model: 'qwen2.5:14b',
      error: null,
    });
    vi.spyOn(client, 'createEvaluation').mockResolvedValue({
      id: 'eval-99',
      status: 'queued',
    } as never);
    const getEvalSpy = vi
      .spyOn(client, 'getEvaluation')
      .mockResolvedValueOnce({ id: 'eval-99', status: 'transcribing' } as never)
      .mockResolvedValueOnce({ id: 'eval-99', status: 'completed' } as never);

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>
    );
    await user.click(screen.getByRole('button', { name: /Tải file ghi âm/i }));

    const file = new File(['audio'], 'test.mp3', { type: 'audio/mpeg' });
    await user.upload(screen.getByTestId('audio-file-input'), file);
    await user.click(screen.getByRole('button', { name: /Phân tích & Chấm điểm/i }));

    await waitFor(() => expect(getEvalSpy).toHaveBeenCalledTimes(2), { timeout: 4000 });
  });
});
