import { useMemo, useState } from 'react';
import type { EvaluationListItem } from '../types/evaluation';

interface ProgressChartProps {
  items: EvaluationListItem[];
}

type SeriesKey = 'overall' | 'pronunciation' | 'grammar' | 'vocabulary' | 'fluency';

const SERIES_CONFIG: { key: SeriesKey; label: string; color: string; field: keyof EvaluationListItem }[] = [
  { key: 'overall', label: 'Tổng', color: '#2563eb', field: 'score_overall' },
  { key: 'pronunciation', label: 'Phát âm', color: '#059669', field: 'score_pronunciation' },
  { key: 'grammar', label: 'Ngữ pháp', color: '#d97706', field: 'score_grammar' },
  { key: 'vocabulary', label: 'Từ vựng', color: '#7c3aed', field: 'score_vocabulary' },
  { key: 'fluency', label: 'Độ trôi chảy', color: '#db2777', field: 'score_fluency' },
];

function formatShortDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' });
}

export function ProgressChart({ items }: ProgressChartProps) {
  const [enabledSeries, setEnabledSeries] = useState<Record<SeriesKey, boolean>>({
    overall: true,
    pronunciation: false,
    grammar: false,
    vocabulary: false,
    fluency: false,
  });

  const completed = useMemo(
    () =>
      items
        .filter((item) => item.status === 'completed' && item.score_overall !== null)
        .slice()
        .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime()),
    [items]
  );

  const toggleSeries = (key: SeriesKey) => {
    setEnabledSeries((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const width = 760;
  const height = 220;
  const padLeft = 42;
  const padRight = 20;
  const padTop = 18;
  const padBottom = 34;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const xForIndex = (index: number, total: number): number => {
    if (total <= 1) return padLeft + plotW / 2;
    return padLeft + (index / (total - 1)) * plotW;
  };

  const yForScore = (score: number): number => {
    const clamped = Math.max(0, Math.min(100, score));
    return padTop + ((100 - clamped) / 100) * plotH;
  };

  return (
    <section className="card stack-md" data-testid="progress-chart">
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          flexWrap: 'wrap',
        }}
      >
        <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Xu hướng điểm theo thời gian</h2>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {SERIES_CONFIG.map((series) => {
            const active = enabledSeries[series.key];
            return (
              <button
                key={series.key}
                type="button"
                onClick={() => toggleSeries(series.key)}
                className="btn btn-sm"
                style={{
                  background: active ? series.color : 'var(--surface-muted)',
                  color: active ? '#fff' : 'var(--text-muted)',
                  borderColor: active ? series.color : 'var(--border)',
                }}
              >
                {series.label}
              </button>
            );
          })}
        </div>
      </div>

      {completed.length === 0 ? (
        <div
          style={{
            padding: '28px 16px',
            textAlign: 'center',
            color: 'var(--text-subtle)',
            background: 'var(--bg)',
            borderRadius: 'var(--radius-md)',
            border: '1px dashed var(--border-strong)',
          }}
        >
          Chưa có bài đánh giá hoàn tất nào để vẽ biểu đồ tiến bộ.
        </div>
      ) : (
        <div style={{ width: '100%', overflowX: 'auto' }}>
          <svg
            viewBox={`0 0 ${width} ${height}`}
            style={{ width: '100%', height: 'auto', display: 'block' }}
            role="img"
            aria-label="Biểu đồ xu hướng điểm theo thời gian"
          >
            {[0, 25, 50, 75, 100].map((tick) => {
              const y = yForScore(tick);
              return (
                <g key={tick}>
                  <line
                    x1={padLeft}
                    x2={width - padRight}
                    y1={y}
                    y2={y}
                    stroke="#e2e8f0"
                    strokeDasharray={tick === 0 ? undefined : '4 4'}
                  />
                  <text
                    x={padLeft - 8}
                    y={y + 4}
                    textAnchor="end"
                    fontSize="11"
                    fill="#64748b"
                  >
                    {tick}
                  </text>
                </g>
              );
            })}

            {SERIES_CONFIG.filter((s) => enabledSeries[s.key]).map((series) => {
              const points = completed
                .map((item, idx) => {
                  const val = item[series.field];
                  if (typeof val !== 'number') return null;
                  return {
                    x: xForIndex(idx, completed.length),
                    y: yForScore(val),
                    val,
                    title: item.title,
                    date: formatShortDate(item.created_at),
                  };
                })
                .filter((p): p is NonNullable<typeof p> => p !== null);

              if (points.length === 0) return null;

              const polyPoints = points.map((p) => `${p.x},${p.y}`).join(' ');

              return (
                <g key={series.key}>
                  {points.length > 1 && (
                    <polyline
                      fill="none"
                      stroke={series.color}
                      strokeWidth="2.5"
                      strokeLinejoin="round"
                      strokeLinecap="round"
                      points={polyPoints}
                    />
                  )}
                  {points.map((pt, i) => (
                    <g key={i}>
                      <circle cx={pt.x} cy={pt.y} r="4.5" fill={series.color} stroke="#fff" strokeWidth="1.5">
                        <title>{`${series.label}: ${pt.val}/100 (${pt.title} - ${pt.date})`}</title>
                      </circle>
                      {series.key === 'overall' && (
                        <text
                          x={pt.x}
                          y={pt.y - 10}
                          textAnchor="middle"
                          fontSize="11"
                          fontWeight="700"
                          fill={series.color}
                        >
                          {pt.val}
                        </text>
                      )}
                    </g>
                  ))}
                </g>
              );
            })}

            {completed.map((item, idx) => {
              const x = xForIndex(idx, completed.length);
              return (
                <text
                  key={item.id}
                  x={x}
                  y={height - 10}
                  textAnchor="middle"
                  fontSize="11"
                  fill="#64748b"
                >
                  {formatShortDate(item.created_at)}
                </text>
              );
            })}
          </svg>
        </div>
      )}
    </section>
  );
}
