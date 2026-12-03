import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { HistoryPage } from './HistoryPage';
import * as client from '../api/client';

describe('HistoryPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders progress chart, searches evaluations, and deletes an entry', async () => {
    const items = [
      {
        id: '1',
        title: 'Standup 1',
        duration_sec: 60,
        status: 'completed',
        score_overall: 70,
        score_pronunciation: 68,
        score_grammar: 72,
        score_vocabulary: 70,
        score_fluency: 70,
        created_at: '2026-12-01T10:00:00Z',
      },
      {
        id: '2',
        title: 'Standup 2',
        duration_sec: 90,
        status: 'completed',
        score_overall: 78,
        score_pronunciation: 76,
        score_grammar: 80,
        score_vocabulary: 78,
        score_fluency: 78,
        created_at: '2026-12-03T10:00:00Z',
      },
    ] as any[];
    const listSpy = vi.spyOn(client, 'listEvaluations').mockResolvedValue(items);
    const delSpy = vi.spyOn(client, 'deleteEvaluation').mockResolvedValue(undefined);
    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <HistoryPage />
      </MemoryRouter>
    );
    expect(await screen.findByText('Standup 1')).toBeInTheDocument();
    expect(screen.getByTestId('progress-chart')).toBeInTheDocument();

    const searchInput = screen.getByPlaceholderText(/Tìm kiếm/i);
    await user.type(searchInput, 'Standup 2');
    await waitFor(() => expect(listSpy).toHaveBeenLastCalledWith('Standup 2'));

    const deleteButtons = screen.getAllByRole('button', { name: /Xóa/i });
    await user.click(deleteButtons[0]);
    expect(delSpy).toHaveBeenCalledWith('1');
  });
});
