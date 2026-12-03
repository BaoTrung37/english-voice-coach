import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { createEvaluation, getEvaluation, getHealth } from '../api/client';
import { AudioRecorder } from '../components/AudioRecorder';
import { AudioUploader } from '../components/AudioUploader';
import type {
  EvaluationStatus,
  FeedbackLanguage,
  HealthResponse,
} from '../types/evaluation';

interface HomePageProps {
  health?: HealthResponse | null;
}

const POLL_INTERVAL_MS = 900;

const PIPELINE_STEPS: { key: EvaluationStatus; label: string }[] = [
  { key: 'converting', label: 'Chuẩn hóa âm thanh' },
  { key: 'transcribing', label: 'Nhận diện giọng nói' },
  { key: 'evaluating', label: 'Chấm điểm & Sửa lỗi' },
];

function getStepState(
  stepKey: EvaluationStatus,
  currentStatus: EvaluationStatus
): 'pending' | 'active' | 'done' {
  const order: EvaluationStatus[] = ['queued', 'converting', 'transcribing', 'evaluating', 'completed'];
  const currentIdx = order.indexOf(currentStatus);
  const stepIdx = order.indexOf(stepKey);
  if (currentIdx === -1) return 'pending';
  if (currentIdx > stepIdx) return 'done';
  if (currentIdx === stepIdx) return 'active';
  return 'pending';
}

export function HomePage({ health: externalHealth }: HomePageProps) {
  const navigate = useNavigate();
  const [localHealth, setLocalHealth] = useState<HealthResponse | null>(externalHealth ?? null);
  const health = externalHealth !== undefined ? externalHealth : localHealth;

  const [inputMode, setInputMode] = useState<'record' | 'upload'>('record');
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [feedbackLanguage, setFeedbackLanguage] = useState<FeedbackLanguage>('vi');
  const [llmModel, setLlmModel] = useState('qwen2.5:14b');

  const [submitting, setSubmitting] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<EvaluationStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pollTimeoutRef = useRef<number | null>(null);

  useEffect(() => {
    if (externalHealth !== undefined) return;
    let active = true;
    getHealth()
      .then((res) => {
        if (!active) return;
        setLocalHealth(res);
      })
      .catch(() => {
        if (!active) return;
        setLocalHealth({
          ffmpeg_available: false,
          whisper_ready: false,
          ollama_connected: false,
          ollama_models: [],
          default_llm_model: 'qwen2.5:14b',
          error: 'Không kết nối được backend hoặc Ollama tại localhost:11434.',
        });
      });
    return () => {
      active = false;
    };
  }, [externalHealth]);

  const modelOptions = useMemo(() => {
    const models = health?.ollama_models ?? [];
    const fallback = health?.default_llm_model || 'qwen2.5:14b';
    if (models.length === 0) return [fallback];
    return models.includes(fallback) ? models : [fallback, ...models];
  }, [health]);

  useEffect(() => {
    if (health?.default_llm_model && !modelOptions.includes(llmModel)) {
      setLlmModel(health.default_llm_model);
    } else if (health?.default_llm_model && llmModel === 'qwen2.5:14b' && modelOptions.includes(health.default_llm_model)) {
      setLlmModel(health.default_llm_model);
    }
  }, [health, modelOptions, llmModel]);

  useEffect(() => {
    return () => {
      if (pollTimeoutRef.current !== null) {
        window.clearTimeout(pollTimeoutRef.current);
      }
    };
  }, []);

  const switchMode = (mode: 'record' | 'upload') => {
    if (submitting || jobId) return;
    setInputMode(mode);
    setAudioFile(null);
    setError(null);
  };

  const pollStatus = (id: string) => {
    pollTimeoutRef.current = window.setTimeout(async () => {
      try {
        const record = await getEvaluation(id);
        setJobStatus(record.status);

        if (record.status === 'completed') {
          navigate(`/evaluations/${record.id}`);
          return;
        }
        if (record.status === 'failed') {
          setError(record.error_message || 'Quá trình đánh giá thất bại. Vui lòng thử lại.');
          setJobId(null);
          return;
        }
        pollStatus(id);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Lỗi khi kiểm tra tiến trình đánh giá.');
        setJobId(null);
      }
    }, POLL_INTERVAL_MS);
  };

  const handleSubmit = async () => {
    if (!audioFile) {
      setError('Vui lòng thu âm hoặc chọn một file audio trước khi phân tích.');
      return;
    }

    setError(null);
    setSubmitting(true);

    try {
      const formData = new FormData();
      formData.append('file', audioFile);
      if (title.trim()) {
        formData.append('title', title.trim());
      }
      formData.append('feedback_language', feedbackLanguage);
      if (llmModel) {
        formData.append('llm_model', llmModel);
      }

      const created = await createEvaluation(formData);
      setJobId(created.id);
      setJobStatus(created.status);
      pollStatus(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể gửi yêu cầu đánh giá.');
    } finally {
      setSubmitting(false);
    }
  };

  const isRunning = submitting || jobId !== null;

  return (
    <div className="stack-lg">
      <div>
        <h1 style={{ margin: '0 0 6px', fontSize: '1.55rem' }}>Đánh giá bài nói tiếng Anh</h1>
        <p style={{ margin: 0, color: 'var(--text-muted)' }}>
          Thu âm trực tiếp hoặc tải file ghi âm sẵn. Toàn bộ xử lý AI chạy 100% cục bộ trên máy của bạn.
        </p>
      </div>

      {health && !health.ollama_connected && (
        <div className="alert alert-warning" role="alert">
          <div>
            <strong>Ollama đang ngoại tuyến:</strong>{' '}
            {health.error || 'Chưa kết nối được Ollama tại localhost:11434. Hãy bật Ollama trước khi chấm điểm.'}
          </div>
        </div>
      )}

      {health && (!health.ffmpeg_available || !health.whisper_ready) && (
        <div className="alert alert-danger" role="alert">
          <div>
            <strong>Thiếu công cụ xử lý local:</strong>{' '}
            {!health.ffmpeg_available ? 'Không tìm thấy ffmpeg. ' : ''}
            {!health.whisper_ready ? 'Chưa sẵn sàng mlx-whisper.' : ''}
          </div>
        </div>
      )}

      <div className="card stack-lg">
        <div>
          <div className="segmented" role="tablist" aria-label="Nguồn âm thanh">
            <button
              type="button"
              className={`segmented-btn${inputMode === 'record' ? ' active' : ''}`}
              onClick={() => switchMode('record')}
              disabled={isRunning}
            >
              Thu âm trực tiếp
            </button>
            <button
              type="button"
              className={`segmented-btn${inputMode === 'upload' ? ' active' : ''}`}
              onClick={() => switchMode('upload')}
              disabled={isRunning}
            >
              Tải file ghi âm
            </button>
          </div>
        </div>

        {inputMode === 'record' ? (
          <AudioRecorder onRecordingComplete={setAudioFile} disabled={isRunning} />
        ) : (
          <AudioUploader
            selectedFile={audioFile}
            onSelectFile={setAudioFile}
            disabled={isRunning}
          />
        )}

        <div className="form-grid">
          <label className="field">
            <span className="field-label">Tiêu đề (tùy chọn)</span>
            <input
              type="text"
              className="text-input"
              placeholder="Ví dụ: Họp standup sáng thứ 2"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={isRunning}
            />
          </label>

          <div className="field">
            <span className="field-label">Ngôn ngữ giải thích</span>
            <div className="radio-group">
              <label className={`radio-pill${feedbackLanguage === 'vi' ? ' selected' : ''}`}>
                <input
                  type="radio"
                  name="feedback_language"
                  value="vi"
                  checked={feedbackLanguage === 'vi'}
                  onChange={() => setFeedbackLanguage('vi')}
                  disabled={isRunning}
                />
                <span>Tiếng Việt</span>
              </label>
              <label className={`radio-pill${feedbackLanguage === 'en' ? ' selected' : ''}`}>
                <input
                  type="radio"
                  name="feedback_language"
                  value="en"
                  checked={feedbackLanguage === 'en'}
                  onChange={() => setFeedbackLanguage('en')}
                  disabled={isRunning}
                />
                <span>English</span>
              </label>
            </div>
          </div>

          <label className="field">
            <span className="field-label">Model LLM (Ollama)</span>
            <select
              className="select-input"
              value={llmModel}
              onChange={(e) => setLlmModel(e.target.value)}
              disabled={isRunning}
            >
              {modelOptions.map((model) => (
                <option key={model} value={model}>
                  {model}
                </option>
              ))}
            </select>
          </label>
        </div>

        {error && (
          <div className="alert alert-danger" role="alert">
            <span>{error}</span>
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleSubmit}
            disabled={!audioFile || isRunning}
          >
            {isRunning ? 'Đang xử lý...' : 'Phân tích & Chấm điểm'}
          </button>
        </div>

        {jobStatus && jobStatus !== 'failed' && (
          <div className="stack-md" aria-live="polite">
            <div style={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--text-muted)' }}>
              Tiến trình xử lý cục bộ {jobStatus === 'queued' ? '(Đang xếp hàng...)' : ''}
            </div>
            <div className="stepper">
              {PIPELINE_STEPS.map((step, index) => {
                const state = getStepState(step.key, jobStatus);
                return (
                  <div
                    key={step.key}
                    className={`step-item${state === 'active' ? ' active' : state === 'done' ? ' done' : ''}`}
                  >
                    <span className="step-badge">
                      {state === 'done' ? '✓' : state === 'active' ? '●' : index + 1}
                    </span>
                    <span>{step.label}</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
