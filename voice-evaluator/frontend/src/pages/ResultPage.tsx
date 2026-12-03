import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { getAudioUrl, getEvaluation, getHealth, reEvaluate } from '../api/client';
import { FeedbackTabs } from '../components/FeedbackTabs';
import { InteractiveTranscript } from '../components/InteractiveTranscript';
import { ScoreSummary } from '../components/ScoreSummary';
import type {
  EvaluationRecord,
  FeedbackLanguage,
  HealthResponse,
} from '../types/evaluation';

const POLL_INTERVAL_MS = 900;
const ACTIVE_STATUSES = new Set(['queued', 'converting', 'transcribing', 'evaluating']);

function formatDate(iso: string): string {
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

export function ResultPage() {
  const { id } = useParams<{ id: string }>();
  const [record, setRecord] = useState<EvaluationRecord | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [currentTime, setCurrentTime] = useState(0);

  const [reLang, setReLang] = useState<FeedbackLanguage>('vi');
  const [reModel, setReModel] = useState('qwen2.5:14b');
  const [reEvaluating, setReEvaluating] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const pollRef = useRef<number | null>(null);

  const clearPoll = () => {
    if (pollRef.current !== null) {
      window.clearTimeout(pollRef.current);
      pollRef.current = null;
    }
  };

  useEffect(() => {
    if (!id) return;
    let active = true;
    setLoading(true);
    setError(null);

    const schedulePoll = () => {
      clearPoll();
      pollRef.current = window.setTimeout(async () => {
        try {
          const latest = await getEvaluation(id);
          if (!active) return;
          setRecord(latest);
          if (ACTIVE_STATUSES.has(latest.status)) {
            schedulePoll();
          } else {
            setReEvaluating(false);
          }
        } catch (err) {
          if (!active) return;
          setError(err instanceof Error ? err.message : 'Lỗi khi tải kết quả.');
          setReEvaluating(false);
        }
      }, POLL_INTERVAL_MS);
    };

    Promise.all([getEvaluation(id), getHealth().catch(() => null)])
      .then(([rec, healthRes]) => {
        if (!active) return;
        setRecord(rec);
        setReLang(rec.feedback_language || 'vi');
        setReModel(rec.llm_model || healthRes?.default_llm_model || 'qwen2.5:14b');
        if (healthRes) setHealth(healthRes);
        if (ACTIVE_STATUSES.has(rec.status)) {
          schedulePoll();
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Không tải được dữ liệu bài đánh giá.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      clearPoll();
    };
  }, [id]);

  const modelOptions = useMemo(() => {
    const models = health?.ollama_models ?? [];
    const set = new Set<string>(models);
    if (record?.llm_model) set.add(record.llm_model);
    if (health?.default_llm_model) set.add(health.default_llm_model);
    if (set.size === 0) set.add('qwen2.5:14b');
    return Array.from(set);
  }, [health, record]);

  const handleSeek = (seconds: number) => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.currentTime = Math.max(0, seconds);
    setCurrentTime(seconds);
    if (typeof audio.play === 'function') {
      audio.play().catch(() => undefined);
    }
  };

  const handleReEvaluate = async () => {
    if (!id) return;
    setError(null);
    setReEvaluating(true);
    try {
      const updated = await reEvaluate(id, {
        feedback_language: reLang,
        llm_model: reModel,
      });
      setRecord(updated);

      const pollAgain = () => {
        clearPoll();
        pollRef.current = window.setTimeout(async () => {
          try {
            const latest = await getEvaluation(id);
            setRecord(latest);
            if (ACTIVE_STATUSES.has(latest.status)) {
              pollAgain();
            } else {
              setReEvaluating(false);
            }
          } catch (err) {
            setError(err instanceof Error ? err.message : 'Lỗi khi chấm lại.');
            setReEvaluating(false);
          }
        }, POLL_INTERVAL_MS);
      };

      if (ACTIVE_STATUSES.has(updated.status)) {
        pollAgain();
      } else {
        setReEvaluating(false);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể chấm lại bài đánh giá.');
      setReEvaluating(false);
    }
  };

  if (loading) {
    return <div className="card">Đang tải báo cáo đánh giá...</div>;
  }

  if (error && !record) {
    return (
      <div className="stack-md">
        <div className="alert alert-danger" role="alert">
          <span>{error}</span>
        </div>
        <Link to="/history" className="btn btn-secondary" style={{ alignSelf: 'flex-start' }}>
          ← Quay lại Lịch sử
        </Link>
      </div>
    );
  }

  if (!record) return null;

  const isProcessing = ACTIVE_STATUSES.has(record.status) || reEvaluating;

  return (
    <div className="stack-lg">
      <div className="result-topbar">
        <div>
          <div style={{ marginBottom: '6px' }}>
            <Link to="/history" style={{ color: 'var(--primary)', fontWeight: 600, fontSize: '0.9rem' }}>
              ← Lịch sử
            </Link>
          </div>
          <h1 style={{ margin: 0, fontSize: '1.45rem' }}>{record.title}</h1>
          <div style={{ color: 'var(--text-subtle)', fontSize: '0.88rem', marginTop: '4px' }}>
            {formatDate(record.created_at)} • Model: {record.llm_model}
          </div>
        </div>

        <div className="reeval-bar">
          <select
            aria-label="Ngôn ngữ chấm lại"
            className="select-input"
            style={{ width: 'auto' }}
            value={reLang}
            onChange={(e) => setReLang(e.target.value as FeedbackLanguage)}
            disabled={isProcessing}
          >
            <option value="vi">Tiếng Việt</option>
            <option value="en">English</option>
          </select>

          <select
            aria-label="Model LLM chấm lại"
            className="select-input"
            style={{ width: 'auto' }}
            value={reModel}
            onChange={(e) => setReModel(e.target.value)}
            disabled={isProcessing}
          >
            {modelOptions.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleReEvaluate}
            disabled={isProcessing || !record.transcript_text}
          >
            {isProcessing ? 'Đang chấm lại...' : 'Chấm lại'}
          </button>
        </div>
      </div>

      {error && (
        <div className="alert alert-danger" role="alert">
          <span>{error}</span>
        </div>
      )}

      {record.status === 'failed' && (
        <div className="alert alert-danger" role="alert">
          <div>
            <strong>Đánh giá thất bại:</strong>{' '}
            {record.error_message || 'Đã xảy ra lỗi trong quá trình xử lý.'}
          </div>
        </div>
      )}

      {ACTIVE_STATUSES.has(record.status) && (
        <div className="alert alert-info" role="status">
          <span>Đang xử lý bài nói ({record.status})... Kết quả sẽ tự động hiển thị khi hoàn tất.</span>
        </div>
      )}

      <section className="card">
        <audio
          ref={audioRef}
          data-testid="result-audio-player"
          controls
          src={getAudioUrl(record.id)}
          style={{ width: '100%' }}
          onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
        />
      </section>

      {record.evaluation && record.score_overall !== null && (
        <ScoreSummary
          scoreOverall={record.score_overall}
          durationSec={record.duration_sec}
          metrics={record.metrics}
          evaluation={record.evaluation}
        />
      )}

      {(record.words || record.transcript_text) && (
        <InteractiveTranscript
          words={record.words ?? []}
          transcriptText={record.transcript_text}
          lowConfidenceWords={record.metrics?.low_confidence_words ?? []}
          grammarIssues={record.evaluation?.grammar_issues ?? []}
          currentTime={currentTime}
          onSeek={handleSeek}
        />
      )}

      {record.evaluation && (
        <FeedbackTabs evaluation={record.evaluation} onSeek={handleSeek} />
      )}
    </div>
  );
}
