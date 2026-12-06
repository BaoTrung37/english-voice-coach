import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { ShadowingLibraryPage } from './ShadowingLibraryPage';
import * as sClient from '../api/shadowingClient';

describe('ShadowingLibraryPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('switches 3 input tabs, validates >600 words, creates text material and deletes item', async () => {
    vi.spyOn(sClient, 'listMaterials').mockResolvedValue([
      {
        id: 'm1',
        title: 'Standup Clip',
        source_type: 'youtube',
        duration_sec: 45,
        ref_wpm: 124,
        sentence_count: 4,
        attempt_count: 2,
        best_score: 84,
        status: 'ready',
        created_at: '2026-12-06T10:00:00Z',
      },
    ]);
    const createTextSpy = vi.spyOn(sClient, 'createTextMaterial').mockResolvedValue({
      id: 'm2',
      status: 'queued',
    } as any);
    vi.spyOn(sClient, 'getMaterial').mockResolvedValue({ id: 'm2', status: 'ready' } as any);
    const delSpy = vi.spyOn(sClient, 'deleteMaterial').mockResolvedValue(undefined);

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ShadowingLibraryPage />
      </MemoryRouter>
    );

    expect(await screen.findByText('Standup Clip')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Đoạn văn tiếng Anh/i }));

    const textarea = screen.getByPlaceholderText(/Dán đoạn văn/i);
    await user.click(textarea);
    await user.paste('word '.repeat(601));
    await user.click(screen.getByRole('button', { name: /Tạo bài mẫu Shadowing/i }));
    expect(await screen.findByText(/600 từ/i)).toBeInTheDocument();

    await user.clear(textarea);
    await user.type(textarea, 'Hello team, let us review the sprint.');
    await user.click(screen.getByRole('button', { name: /Tạo bài mẫu Shadowing/i }));
    await waitFor(() => expect(createTextSpy).toHaveBeenCalled());

    await user.click(screen.getByRole('button', { name: /Xóa/i }));
    expect(delSpy).toHaveBeenCalledWith('m1');
  });

  it('validates YouTube URL and allows switching to Audio upload tab', async () => {
    vi.spyOn(sClient, 'listMaterials').mockResolvedValue([]);
    const ytSpy = vi.spyOn(sClient, 'createYouTubeMaterial').mockResolvedValue({
      id: 'yt-1',
      status: 'ready',
    } as any);

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ShadowingLibraryPage />
      </MemoryRouter>
    );

    const urlInput = await screen.findByLabelText(/URL YouTube/i);
    await user.type(urlInput, 'https://vimeo.com/123');
    await user.click(screen.getByRole('button', { name: /Tạo bài mẫu Shadowing/i }));
    expect(await screen.findByText(/link YouTube hợp lệ/i)).toBeInTheDocument();

    await user.clear(urlInput);
    await user.type(urlInput, 'https://youtu.be/abc123');
    await user.click(screen.getByRole('button', { name: /Tạo bài mẫu Shadowing/i }));
    await waitFor(() =>
      expect(ytSpy).toHaveBeenCalledWith(
        expect.objectContaining({ url: 'https://youtu.be/abc123', start_sec: 0, end_sec: null })
      )
    );

    await user.click(screen.getByRole('button', { name: /Tải file Audio/i }));
    expect(screen.getByLabelText(/Chọn file audio mẫu/i)).toBeInTheDocument();
  });
});
