import { useState } from 'react';
import type { EvaluationFeedback } from '../types/evaluation';

interface FeedbackTabsProps {
  evaluation: EvaluationFeedback;
  onSeek: (seconds: number) => void;
}

type TabKey = 'grammar' | 'pronunciation' | 'natural' | 'vocabulary';

function formatTimestamp(sec: number): string {
  const total = Math.max(0, Math.floor(sec));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function FeedbackTabs({ evaluation, onSeek }: FeedbackTabsProps) {
  const [activeTab, setActiveTab] = useState<TabKey>('grammar');

  const tabs: { key: TabKey; label: string }[] = [
    { key: 'grammar', label: `Ngữ pháp (${evaluation.grammar_issues.length})` },
    { key: 'pronunciation', label: `Phát âm (${evaluation.pronunciation_issues.length})` },
    { key: 'natural', label: `Diễn đạt tự nhiên (${evaluation.natural_phrasings.length})` },
    { key: 'vocabulary', label: `Từ vựng (${evaluation.vocabulary_notes.length})` },
  ];

  return (
    <section className="card">
      <div className="tab-list" role="tablist" aria-label="Chi tiết phản hồi">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.key}
            className="tab-btn"
            onClick={() => setActiveTab(tab.key)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <div className="feedback-list" role="tabpanel">
        {activeTab === 'grammar' && (
          <>
            {evaluation.grammar_issues.length === 0 ? (
              <p style={{ color: 'var(--text-muted)', margin: 0 }}>
                Không phát hiện lỗi ngữ pháp đáng kể.
              </p>
            ) : (
              evaluation.grammar_issues.map((issue, idx) => (
                <div key={idx} className="feedback-card">
                  <div className="feedback-card-head">
                    <strong style={{ color: 'var(--danger)' }}>“{issue.original}”</strong>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span className={`severity-badge severity-${issue.severity}`}>
                        {issue.severity}
                      </span>
                      {typeof issue.start_time === 'number' && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => onSeek(issue.start_time!)}
                        >
                          ▶ {formatTimestamp(issue.start_time)}
                        </button>
                      )}
                    </div>
                  </div>
                  <div style={{ color: 'var(--success)', fontWeight: 600 }}>
                    → Sửa: “{issue.corrected}”
                  </div>
                  <div style={{ fontSize: '0.92rem', color: 'var(--text-muted)' }}>
                    {issue.explanation}
                  </div>
                </div>
              ))
            )}
          </>
        )}

        {activeTab === 'pronunciation' && (
          <>
            {evaluation.pronunciation_issues.length === 0 ? (
              <p style={{ color: 'var(--text-muted)', margin: 0 }}>
                Các từ đều được nhận diện rõ ràng, không có điểm phát âm đáng lo ngại.
              </p>
            ) : (
              evaluation.pronunciation_issues.map((item, idx) => (
                <div key={idx} className="feedback-card">
                  <div className="feedback-card-head">
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '1.05rem' }}>{item.word}</strong>
                      <span style={{ color: 'var(--primary)', fontFamily: 'monospace' }}>
                        {item.ipa}
                      </span>
                      <span className="metric-chip">
                        Độ rõ: {Math.round(item.confidence * 100)}%
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => onSeek(item.timestamp)}
                    >
                      ▶ {formatTimestamp(item.timestamp)}
                    </button>
                  </div>
                  <div style={{ fontSize: '0.92rem', color: 'var(--text-muted)' }}>{item.tip}</div>
                </div>
              ))
            )}
          </>
        )}

        {activeTab === 'natural' && (
          <>
            {evaluation.natural_phrasings.length === 0 ? (
              <p style={{ color: 'var(--text-muted)', margin: 0 }}>
                Cách diễn đạt của bạn đã khá tự nhiên.
              </p>
            ) : (
              evaluation.natural_phrasings.map((item, idx) => (
                <div key={idx} className="feedback-card">
                  <div className="feedback-card-head">
                    <span style={{ color: 'var(--text-muted)' }}>Bạn nói: “{item.original}”</span>
                    {typeof item.start_time === 'number' && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => onSeek(item.start_time!)}
                      >
                        ▶ {formatTimestamp(item.start_time)}
                      </button>
                    )}
                  </div>
                  <div style={{ color: 'var(--primary)', fontWeight: 600 }}>
                    → Tự nhiên hơn: “{item.improved}”
                  </div>
                  <div style={{ fontSize: '0.92rem', color: 'var(--text-muted)' }}>{item.reason}</div>
                </div>
              ))
            )}
          </>
        )}

        {activeTab === 'vocabulary' && (
          <>
            {evaluation.vocabulary_notes.length === 0 ? (
              <p style={{ color: 'var(--text-muted)', margin: 0 }}>
                Chưa có ghi chú từ vựng bổ sung.
              </p>
            ) : (
              evaluation.vocabulary_notes.map((note, idx) => (
                <div key={idx} className="feedback-card">
                  <div className="feedback-card-head">
                    <strong>“{note.phrase}”</strong>
                    <span className={`severity-badge type-${note.type}`}>
                      {note.type === 'good' ? 'Điểm sáng' : 'Nâng cấp'}
                    </span>
                  </div>
                  {note.suggestion && (
                    <div style={{ color: 'var(--primary)', fontWeight: 600 }}>
                      → Gợi ý: {note.suggestion}
                    </div>
                  )}
                  <div style={{ fontSize: '0.92rem', color: 'var(--text-muted)' }}>
                    {note.explanation}
                  </div>
                </div>
              ))
            )}
          </>
        )}
      </div>
    </section>
  );
}
