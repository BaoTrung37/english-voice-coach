import { useRef } from 'react';
import { getAttemptAudioUrl } from '../api/shadowingClient';
import type { ShadowingAttemptRecord, WordDiffItem } from '../types/shadowing';

interface ShadowingResultPanelProps {
  attempt: ShadowingAttemptRecord;
  onPlayReference: (sentenceIndex: number | null) => void;
}

function paceLabel(pace: 'too_slow' | 'good' | 'too_fast'): string {
  switch (pace) {
    case 'too_slow':
      return 'Hơi chậm';
    case 'good':
      return 'Khớp nhịp';
    case 'too_fast':
      return 'Hơi nhanh';
  }
}

function issueLabel(issueType: 'mispronounced' | 'low_confidence' | 'missed'): string {
  switch (issueType) {
    case 'mispronounced':
      return 'Đọc nhầm';
    case 'low_confidence':
      return 'Phát âm yếu';
    case 'missed':
      return 'Bỏ sót';
  }
}

function diffClassName(item: WordDiffItem): string {
  const classes = ['diff-chip', `diff-${item.status}`];
  if (
    item.status !== 'missed' &&
    item.confidence !== null &&
    item.confidence !== undefined &&
    item.confidence < 0.65
  ) {
    classes.push('diff-low-conf');
  }
  return classes.join(' ');
}

function diffLabel(item: WordDiffItem): string {
  if (item.status === 'correct') {
    return item.ref_word || item.spoken_word || '';
  }
  if (item.status === 'substituted') {
    return `${item.ref_word ?? ''} → ${item.spoken_word ?? ''}`;
  }
  if (item.status === 'missed') {
    return item.ref_word || '';
  }
  return `+ ${item.spoken_word ?? ''}`;
}

export function ShadowingResultPanel({
  attempt,
  onPlayReference,
}: ShadowingResultPanelProps) {
  const userAudioRef = useRef<HTMLAudioElement | null>(null);

  const overall = attempt.score_overall ?? 0;
  const accuracy = attempt.score_accuracy ?? 0;
  const pronunciation = attempt.score_pronunciation ?? 0;
  const rhythm = attempt.score_rhythm_fluency ?? 0;

  const playUserRecording = (seekSec = 0) => {
    const audio = userAudioRef.current;
    if (!audio) return;
    audio.currentTime = Math.max(0, seekSec);
    if (typeof audio.play === 'function') {
      audio.play().catch(() => undefined);
    }
  };

  return (
    <section className="card stack-md">
      <div className="result-topbar">
        <div>
          <h2 style={{ margin: 0, fontSize: '1.2rem' }}>Kết quả lần nhại gần nhất</h2>
          <div style={{ fontSize: '0.86rem', color: 'var(--text-subtle)', marginTop: '2px' }}>
            {attempt.sentence_index !== null
              ? `Câu #${attempt.sentence_index + 1}`
              : 'Luyện cả bài'}
          </div>
        </div>
      </div>

      <div className="score-summary-grid">
        <div className="overall-ring" aria-label={`Điểm tổng ${overall} trên 100`}>
          <svg width="156" height="156" viewBox="0 0 156 156" aria-hidden="true">
            <circle cx="78" cy="78" r="64" fill="none" stroke="#e2e8f0" strokeWidth="12" />
            <circle
              cx="78"
              cy="78"
              r="64"
              fill="none"
              stroke="#2563eb"
              strokeWidth="12"
              strokeLinecap="round"
              strokeDasharray={2 * Math.PI * 64}
              strokeDashoffset={2 * Math.PI * 64 * (1 - overall / 100)}
              transform="rotate(-90 78 78)"
            />
          </svg>
          <div className="overall-ring-text">
            <div className="overall-number">{overall}</div>
            <div className="overall-caption">/ 100 điểm</div>
          </div>
        </div>

        <div className="score-bars">
          <div className="score-bar-row">
            <span>Độ chính xác</span>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${accuracy}%` }} />
            </div>
            <strong>{accuracy}</strong>
          </div>
          <div className="score-bar-row">
            <span>Phát âm</span>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${pronunciation}%` }} />
            </div>
            <strong>{pronunciation}</strong>
          </div>
          <div className="score-bar-row">
            <span>Nhịp điệu</span>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${rhythm}%` }} />
            </div>
            <strong>{rhythm}</strong>
          </div>
        </div>
      </div>

      {attempt.metrics && (
        <div className="metrics-strip">
          <span className="metric-chip">
            Tốc độ của bạn: {Math.round(attempt.metrics.wpm)} WPM
          </span>
          <span className="metric-chip">Giọng mẫu: {Math.round(attempt.ref_wpm)} WPM</span>
          {attempt.duration_sec !== null && (
            <span className="metric-chip">
              Thời lượng: {attempt.duration_sec.toFixed(1)}s / {attempt.ref_duration_sec.toFixed(1)}s
            </span>
          )}
          <span className="metric-chip">
            Ngắt dài (&gt;1s): {attempt.metrics.long_pauses.length}
          </span>
        </div>
      )}

      <div className="compare-audio-bar">
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => onPlayReference(attempt.sentence_index)}
        >
          ▶ Nghe giọng mẫu
        </button>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => playUserRecording(0)}
        >
          ▶ Nghe giọng của bạn
        </button>
        <audio
          ref={userAudioRef}
          controls
          preload="metadata"
          src={getAttemptAudioUrl(attempt.id)}
          aria-label="Audio lần nhại của bạn"
          style={{ flex: 1, minWidth: '220px', height: '36px' }}
        />
      </div>

      {attempt.word_diff && attempt.word_diff.length > 0 && (
        <div className="stack-md">
          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
            <h3 style={{ margin: 0, fontSize: '1rem' }}>Đối chiếu từng từ</h3>
            <div className="transcript-legend">
              <span className="legend-item">
                <span className="legend-swatch diff-correct" /> Đúng
              </span>
              <span className="legend-item">
                <span className="legend-swatch diff-substituted" /> Đọc nhầm
              </span>
              <span className="legend-item">
                <span className="legend-swatch diff-missed" /> Bỏ sót
              </span>
              <span className="legend-item">
                <span className="legend-swatch diff-extra" /> Thêm thừa
              </span>
              <span className="legend-item">
                <span className="legend-swatch diff-low-conf" /> Phát âm yếu (&lt;0.65)
              </span>
            </div>
          </div>

          <div className="word-diff-flow">
            {attempt.word_diff.map((item, idx) => (
              <button
                key={`${idx}-${item.ref_word || item.spoken_word}`}
                type="button"
                className={diffClassName(item)}
                onClick={() => {
                  if (item.start !== null && item.start !== undefined) {
                    playUserRecording(item.start);
                  }
                }}
                title={
                  item.confidence !== null && item.confidence !== undefined
                    ? `Độ rõ Whisper: ${item.confidence.toFixed(2)}`
                    : undefined
                }
              >
                <span>{diffLabel(item)}</span>
                {item.confidence !== null &&
                  item.confidence !== undefined &&
                  item.confidence < 0.65 && (
                    <small style={{ opacity: 0.85 }}>({item.confidence.toFixed(2)})</small>
                  )}
              </button>
            ))}
          </div>
        </div>
      )}

      {attempt.feedback && (
        <div className="stack-md">
          <div className="summary-box">
            <h4>Nhận xét tổng quan</h4>
            <p style={{ margin: '0 0 10px', color: 'var(--text-muted)' }}>
              {attempt.feedback.summary.overall_comment}
            </p>
            <div className="summary-columns" style={{ marginTop: 0 }}>
              <div>
                <strong>Điểm tốt</strong>
                <ul>
                  {attempt.feedback.summary.strengths.map((s, idx) => (
                    <li key={idx}>{s}</li>
                  ))}
                </ul>
              </div>
              <div>
                <strong>Cần cải thiện</strong>
                <ul>
                  {attempt.feedback.summary.improvements.map((s, idx) => (
                    <li key={idx}>{s}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>

          {attempt.feedback.pronunciation_tips.length > 0 && (
            <div className="stack-md">
              <h3 style={{ margin: 0, fontSize: '1rem' }}>Từ cần luyện phát âm</h3>
              <div className="feedback-list" style={{ marginTop: 0 }}>
                {attempt.feedback.pronunciation_tips.map((tip, idx) => (
                  <div key={`${tip.word}-${idx}`} className="feedback-card">
                    <div className="feedback-card-head">
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <strong>{tip.word}</strong>
                        <span style={{ color: 'var(--primary)', fontFamily: 'monospace' }}>
                          {tip.ipa}
                        </span>
                      </div>
                      <span className="severity-badge severity-moderate">
                        {issueLabel(tip.issue_type)}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.92rem', color: 'var(--text-muted)' }}>{tip.tip}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="feedback-card">
            <div className="feedback-card-head">
              <strong>Nhịp điệu &amp; Trôi chảy</strong>
              <span className="severity-badge type-upgrade">
                {paceLabel(attempt.feedback.rhythm_feedback.pace_comparison)}
              </span>
            </div>
            <div style={{ fontSize: '0.92rem', color: 'var(--text-muted)' }}>
              {attempt.feedback.rhythm_feedback.comment}
            </div>
            {attempt.feedback.rhythm_feedback.tips.length > 0 && (
              <ul style={{ margin: '4px 0 0', paddingLeft: '18px', fontSize: '0.88rem', color: 'var(--text-muted)' }}>
                {attempt.feedback.rhythm_feedback.tips.map((t, idx) => (
                  <li key={idx}>{t}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
