import type { AcousticMetrics, EvaluationFeedback } from '../types/evaluation';

interface ScoreSummaryProps {
  scoreOverall: number;
  durationSec: number | null;
  metrics: AcousticMetrics | null;
  evaluation: EvaluationFeedback;
}

function formatDuration(sec: number | null): string {
  if (sec === null || !Number.isFinite(sec)) return '--:--';
  const total = Math.max(0, Math.round(sec));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function scoreColor(score: number): string {
  if (score >= 80) return '#059669';
  if (score >= 65) return '#2563eb';
  if (score >= 50) return '#d97706';
  return '#dc2626';
}

export function ScoreSummary({
  scoreOverall,
  durationSec,
  metrics,
  evaluation,
}: ScoreSummaryProps) {
  const { scores, summary } = evaluation;
  const radius = 64;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, scoreOverall));
  const strokeDashoffset = circumference - (clamped / 100) * circumference;

  const fillerCount = metrics
    ? Object.values(metrics.filler_words || {}).reduce((acc, n) => acc + n, 0)
    : 0;

  const subScores = [
    { label: 'Phát âm', value: scores.pronunciation },
    { label: 'Ngữ pháp', value: scores.grammar },
    { label: 'Từ vựng', value: scores.vocabulary },
    { label: 'Độ trôi chảy', value: scores.fluency },
  ];

  return (
    <section className="card">
      <div className="score-summary-grid">
        <div className="overall-ring">
          <svg width="156" height="156" viewBox="0 0 156 156" aria-hidden="true">
            <circle
              cx="78"
              cy="78"
              r={radius}
              fill="none"
              stroke="#e2e8f0"
              strokeWidth="12"
            />
            <circle
              cx="78"
              cy="78"
              r={radius}
              fill="none"
              stroke={scoreColor(clamped)}
              strokeWidth="12"
              strokeLinecap="round"
              strokeDasharray={circumference}
              strokeDashoffset={strokeDashoffset}
              transform="rotate(-90 78 78)"
            />
          </svg>
          <div className="overall-ring-text">
            <div className="overall-number">{clamped}</div>
            <div className="overall-caption">Tổng / 100</div>
          </div>
        </div>

        <div className="score-bars">
          {subScores.map((item) => (
            <div key={item.label} className="score-bar-row">
              <span style={{ fontWeight: 600 }}>{item.label}</span>
              <div className="bar-track" aria-label={`${item.label}: ${item.value}/100`}>
                <div
                  className="bar-fill"
                  style={{
                    width: `${Math.max(0, Math.min(100, item.value))}%`,
                    background: scoreColor(item.value),
                  }}
                />
              </div>
              <span style={{ textAlign: 'right', fontWeight: 700 }}>{item.value}</span>
            </div>
          ))}
        </div>
      </div>

      {metrics && (
        <div className="metrics-strip">
          <span className="metric-chip">Tốc độ: {Math.round(metrics.wpm)} WPM</span>
          <span className="metric-chip">Thời lượng: {formatDuration(durationSec)}</span>
          <span className="metric-chip">Ngắt dài: {metrics.pause_count}</span>
          <span className="metric-chip">Từ đệm: {fillerCount}</span>
          <span className="metric-chip">
            Độ rõ TB: {Math.round(metrics.avg_word_confidence * 100)}%
          </span>
        </div>
      )}

      {summary.overall_comment && (
        <p style={{ margin: '16px 0 0', color: 'var(--text)' }}>{summary.overall_comment}</p>
      )}

      {(summary.strengths.length > 0 || summary.improvements.length > 0) && (
        <div className="summary-columns">
          <div className="summary-box">
            <h4 style={{ color: '#065f46' }}>Điểm mạnh</h4>
            {summary.strengths.length > 0 ? (
              <ul>
                {summary.strengths.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            ) : (
              <div style={{ fontSize: '0.86rem', color: 'var(--text-subtle)' }}>Chưa có ghi chú.</div>
            )}
          </div>
          <div className="summary-box">
            <h4 style={{ color: '#92400e' }}>Cần cải thiện</h4>
            {summary.improvements.length > 0 ? (
              <ul>
                {summary.improvements.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            ) : (
              <div style={{ fontSize: '0.86rem', color: 'var(--text-subtle)' }}>Chưa có ghi chú.</div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
