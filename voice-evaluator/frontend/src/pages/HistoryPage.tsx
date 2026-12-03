import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { deleteEvaluation, listEvaluations } from '../api/client';
import { ProgressChart } from '../components/ProgressChart';
import type { EvaluationListItem } from '../types/evaluation';

function formatDuration(sec: number | null): string {
  if (sec === null || !Number.isFinite(sec)) return '--:--';
  const total = Math.max(0, Math.round(sec));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function statusLabel(status: EvaluationListItem['status']): string {
  switch (status) {
    case 'completed':
      return 'Hoàn tất';
    case 'failed':
      return 'Thất bại';
    case 'queued':
      return 'Đang chờ';
    case 'converting':
      return 'Đang chuẩn hóa';
    case 'transcribing':
      return 'Đang nhận diện';
    case 'evaluating':
      return 'Đang chấm điểm';
    default:
      return status;
  }
}

export function HistoryPage() {
  const [items, setItems] = useState<EvaluationListItem[]>([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const didMountRef = useRef(false);

  const loadList = async (q?: string) => {
    setError(null);
    try {
      const data = await listEvaluations(q);
      setItems(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể tải lịch sử đánh giá.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadList();
  }, []);

  useEffect(() => {
    if (!didMountRef.current) {
      didMountRef.current = true;
      return;
    }
    const timer = window.setTimeout(() => {
      loadList(query.trim() || undefined);
    }, 220);

    return () => {
      window.clearTimeout(timer);
    };
  }, [query]);

  const handleDelete = async (id: string) => {
    setDeletingId(id);
    setError(null);
    try {
      await deleteEvaluation(id);
      setItems((prev) => prev.filter((item) => item.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể xóa bản ghi.');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="stack-lg">
      <div>
        <h1 style={{ margin: '0 0 6px', fontSize: '1.55rem' }}>Lịch sử &amp; Tiến bộ</h1>
        <p style={{ margin: 0, color: 'var(--text-muted)' }}>
          Theo dõi xu hướng điểm nói tiếng Anh qua từng buổi luyện tập và xem lại chi tiết lỗi.
        </p>
      </div>

      <ProgressChart items={items} />

      <section className="card stack-md">
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            flexWrap: 'wrap',
          }}
        >
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Danh sách bài nói ({items.length})</h2>
          <input
            type="search"
            className="text-input"
            style={{ maxWidth: '340px' }}
            placeholder="Tìm kiếm theo tiêu đề hoặc transcript..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Tìm kiếm lịch sử đánh giá"
          />
        </div>

        {error && (
          <div className="alert alert-danger" role="alert">
            <span>{error}</span>
          </div>
        )}

        {loading ? (
          <div style={{ color: 'var(--text-subtle)' }}>Đang tải danh sách...</div>
        ) : items.length === 0 ? (
          <div style={{ color: 'var(--text-subtle)', padding: '12px 0' }}>
            {query.trim()
              ? 'Không tìm thấy bài đánh giá nào khớp từ khóa.'
              : 'Chưa có bài đánh giá nào. Hãy bắt đầu thu âm hoặc tải file ở trang Đánh giá mới.'}
          </div>
        ) : (
          <div className="stack-md">
            {items.map((item) => (
              <div key={item.id} className="history-row">
                <div>
                  <div style={{ fontWeight: 700, fontSize: '1rem' }}>{item.title}</div>
                  <div className="history-meta">
                    <span>{formatDateTime(item.created_at)}</span>
                    <span>Thời lượng: {formatDuration(item.duration_sec)}</span>
                    <span>Trạng thái: {statusLabel(item.status)}</span>
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  {item.score_overall !== null && (
                    <span className="score-pill">{item.score_overall}/100</span>
                  )}
                  <Link to={`/evaluations/${item.id}`} className="btn btn-secondary btn-sm">
                    Xem
                  </Link>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => handleDelete(item.id)}
                    disabled={deletingId === item.id}
                  >
                    {deletingId === item.id ? 'Đang xóa...' : 'Xóa'}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
