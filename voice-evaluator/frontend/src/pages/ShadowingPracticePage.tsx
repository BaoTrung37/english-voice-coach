import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { getHealth } from '../api/client';
import {
  createAttempt,
  deleteAttempt,
  getAttempt,
  getMaterial,
  listAttempts,
  updateSentence,
} from '../api/shadowingClient';
import { AudioRecorder } from '../components/AudioRecorder';
import { ShadowingPlayer } from '../components/ShadowingPlayer';
import { ShadowingResultPanel } from '../components/ShadowingResultPanel';
import type { FeedbackLanguage, HealthResponse } from '../types/evaluation';
import type {
  ShadowingAttemptListItem,
  ShadowingAttemptRecord,
  ShadowingAttemptStatus,
  ShadowingMaterialRecord,
} from '../types/shadowing';

interface ShadowingPracticePageProps {
  health?: HealthResponse | null;
}

const POLL_INTERVAL_MS = 900;
const ACTIVE_MATERIAL_STATUSES = new Set([
  'queued',
  'downloading',
  'synthesizing',
  'converting',
  'transcribing',
]);
const ACTIVE_ATTEMPT_STATUSES = new Set<ShadowingAttemptStatus>([
  'queued',
  'converting',
  'transcribing',
  'evaluating',
]);

function attemptStatusLabel(status: ShadowingAttemptStatus): string {
  switch (status) {
    case 'queued':
      return 'Đang xếp hàng...';
    case 'converting':
      return 'Đang chuẩn hóa âm thanh...';
    case 'transcribing':
      return 'Đang nhận diện lời nhại (Whisper)...';
    case 'evaluating':
      return 'Đang chấm điểm phát âm & nhịp điệu...';
    case 'completed':
      return 'Hoàn tất';
    case 'failed':
      return 'Thất bại';
  }
}

export function ShadowingPracticePage({ health: externalHealth }: ShadowingPracticePageProps) {
  const { id } = useParams<{ id: string }>();

  const [localHealth, setLocalHealth] = useState<HealthResponse | null>(externalHealth ?? null);
  const health = externalHealth !== undefined ? externalHealth : localHealth;

  const [material, setMaterial] = useState<ShadowingMaterialRecord | null>(null);
  const [attempts, setAttempts] = useState<ShadowingAttemptListItem[]>([]);
  const [selectedAttempt, setSelectedAttempt] = useState<ShadowingAttemptRecord | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [practiceMode, setPracticeMode] = useState<'sentence' | 'full'>('sentence');
  const [selectedSentenceIdx, setSelectedSentenceIdx] = useState<number>(0);
  const [blindMode, setBlindMode] = useState<boolean>(false);

  const [recordedFile, setRecordedFile] = useState<File | null>(null);
  const [feedbackLanguage, setFeedbackLanguage] = useState<FeedbackLanguage>('vi');
  const [llmModel, setLlmModel] = useState<string>('qwen2.5:14b');
  const [submittingAttempt, setSubmittingAttempt] = useState<boolean>(false);
  const [attemptStatus, setAttemptStatus] = useState<ShadowingAttemptStatus | null>(null);
  const [attemptError, setAttemptError] = useState<string | null>(null);

  const refAudioRef = useRef<HTMLAudioElement | null>(null);
  const materialPollRef = useRef<number | null>(null);
  const attemptPollRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  const clearMaterialPoll = () => {
    if (materialPollRef.current !== null) {
      window.clearTimeout(materialPollRef.current);
      materialPollRef.current = null;
    }
  };

  const clearAttemptPoll = () => {
    if (attemptPollRef.current !== null) {
      window.clearTimeout(attemptPollRef.current);
      attemptPollRef.current = null;
    }
  };

  useEffect(() => {
    if (externalHealth !== undefined) return;
    let active = true;
    getHealth()
      .then((res) => {
        if (active) setLocalHealth(res);
      })
      .catch(() => undefined);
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
    }
  }, [health, modelOptions, llmModel]);

  useEffect(() => {
    if (!id) return;
    mountedRef.current = true;
    setLoading(true);
    setError(null);

    const scheduleMaterialPoll = () => {
      clearMaterialPoll();
      materialPollRef.current = window.setTimeout(async () => {
        try {
          const latest = await getMaterial(id);
          if (!mountedRef.current) return;
          setMaterial(latest);
          if (ACTIVE_MATERIAL_STATUSES.has(latest.status)) {
            scheduleMaterialPoll();
          }
        } catch (err) {
          if (!mountedRef.current) return;
          setError(err instanceof Error ? err.message : 'Lỗi khi tải bài mẫu.');
        }
      }, POLL_INTERVAL_MS);
    };

    Promise.all([getMaterial(id), listAttempts(id).catch(() => [])])
      .then(async ([mat, attList]) => {
        if (!mountedRef.current) return;
        setMaterial(mat);
        setAttempts(attList);
        if (mat.sentences.length > 0) {
          setSelectedSentenceIdx(mat.sentences[0].index);
        }
        if (ACTIVE_MATERIAL_STATUSES.has(mat.status)) {
          scheduleMaterialPoll();
        }
        const firstCompleted = attList.find((a) => a.status === 'completed') ?? attList[0];
        if (firstCompleted) {
          try {
            const full = await getAttempt(firstCompleted.id);
            if (mountedRef.current) setSelectedAttempt(full);
          } catch {
            // Keep list rendered even if fetching detail fails
          }
        }
      })
      .catch((err) => {
        if (!mountedRef.current) return;
        setError(err instanceof Error ? err.message : 'Không tải được bài mẫu Shadowing.');
      })
      .finally(() => {
        if (mountedRef.current) setLoading(false);
      });

    return () => {
      mountedRef.current = false;
      clearMaterialPoll();
      clearAttemptPoll();
    };
  }, [id]);

  const handleUpdateSentence = async (sentenceIndex: number, text: string) => {
    if (!id) return;
    const updated = await updateSentence(id, sentenceIndex, text);
    setMaterial(updated);
  };

  const handlePlayReference = (sentenceIndex: number | null) => {
    const audio = refAudioRef.current;
    if (!audio || !material) return;
    if (sentenceIndex !== null) {
      const target = material.sentences.find((s) => s.index === sentenceIndex);
      if (target) {
        setPracticeMode('sentence');
        setSelectedSentenceIdx(target.index);
        audio.currentTime = Math.max(0, target.start);
        if (typeof audio.play === 'function') {
          audio.play().catch(() => undefined);
        }
        return;
      }
    }
    audio.currentTime = 0;
    if (typeof audio.play === 'function') {
      audio.play().catch(() => undefined);
    }
  };

  const pollAttempt = (attemptId: string) => {
    clearAttemptPoll();
    attemptPollRef.current = window.setTimeout(async () => {
      try {
        const latest = await getAttempt(attemptId);
        if (!mountedRef.current) return;
        setAttemptStatus(latest.status);

        if (latest.status === 'completed') {
          setSelectedAttempt(latest);
          setSubmittingAttempt(false);
          setAttemptStatus(null);
          setRecordedFile(null);
          if (id) {
            listAttempts(id)
              .then((list) => {
                if (mountedRef.current) setAttempts(list);
              })
              .catch(() => undefined);
          }
          return;
        }
        if (latest.status === 'failed') {
          setAttemptError(latest.error_message || 'Chấm điểm lần nhại thất bại.');
          setSubmittingAttempt(false);
          setAttemptStatus(null);
          return;
        }
        pollAttempt(attemptId);
      } catch (err) {
        if (!mountedRef.current) return;
        setAttemptError(err instanceof Error ? err.message : 'Lỗi khi kiểm tra tiến trình chấm.');
        setSubmittingAttempt(false);
        setAttemptStatus(null);
      }
    }, POLL_INTERVAL_MS);
  };

  const handleSubmitAttempt = async () => {
    if (!id || !recordedFile) {
      setAttemptError('Vui lòng thu âm phần nói nhại của bạn trước khi chấm điểm.');
      return;
    }
    setAttemptError(null);
    setSubmittingAttempt(true);

    try {
      const formData = new FormData();
      formData.append('file', recordedFile);
      if (practiceMode === 'sentence') {
        formData.append('sentence_index', String(selectedSentenceIdx));
      }
      formData.append('feedback_language', feedbackLanguage);
      if (llmModel) {
        formData.append('llm_model', llmModel);
      }

      const created = await createAttempt(id, formData);
      setAttemptStatus(created.status);
      if (created.status === 'completed') {
        setSelectedAttempt(created);
        setSubmittingAttempt(false);
        setAttemptStatus(null);
        const list = await listAttempts(id);
        setAttempts(list);
      } else if (ACTIVE_ATTEMPT_STATUSES.has(created.status)) {
        pollAttempt(created.id);
      } else {
        setAttemptError(created.error_message || 'Không thể chấm điểm lần nhại.');
        setSubmittingAttempt(false);
      }
    } catch (err) {
      setAttemptError(err instanceof Error ? err.message : 'Không thể gửi bản thu nhại.');
      setSubmittingAttempt(false);
      setAttemptStatus(null);
    }
  };

  const handleSelectHistoryAttempt = async (attemptId: string) => {
    try {
      const full = await getAttempt(attemptId);
      setSelectedAttempt(full);
    } catch (err) {
      setAttemptError(err instanceof Error ? err.message : 'Không tải được chi tiết lần nhại.');
    }
  };

  const handleDeleteAttempt = async (attemptId: string) => {
    try {
      await deleteAttempt(attemptId);
      setAttempts((prev) => prev.filter((a) => a.id !== attemptId));
      if (selectedAttempt?.id === attemptId) {
        setSelectedAttempt(null);
      }
    } catch (err) {
      setAttemptError(err instanceof Error ? err.message : 'Không thể xóa lần nhại.');
    }
  };

  if (loading) {
    return <div className="card">Đang tải phòng luyện Shadowing...</div>;
  }

  if (error || !material) {
    return (
      <div className="card stack-md">
        <div className="alert alert-danger" role="alert">
          <span>{error || 'Không tìm thấy bài mẫu Shadowing.'}</span>
        </div>
        <div>
          <Link to="/shadowing" className="btn btn-secondary">
            ← Quay lại Thư viện
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <div className="result-topbar" style={{ alignItems: 'flex-end' }}>
        <div className="shadowing-title-block">
          <Link to="/shadowing" className="btn btn-secondary btn-sm" style={{ alignSelf: 'flex-start' }}>
            ← Thư viện
          </Link>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <h1 style={{ margin: 0, fontSize: '1.45rem' }}>{material.title}</h1>
            {material.was_trimmed && (
              <span className="badge badge-trimmed">Đã cắt tối đa 3 phút</span>
            )}
          </div>
          <div className="history-meta">
            {material.ref_wpm !== null && <span>Tốc độ mẫu: {Math.round(material.ref_wpm)} WPM</span>}
            <span>{material.sentences.length} câu</span>
            {material.source_type === 'youtube' && material.source_url && (
              <a
                href={material.source_url}
                target="_blank"
                rel="noreferrer"
                style={{ color: 'var(--primary)', fontWeight: 600 }}
              >
                Mở video YouTube ↗
              </a>
            )}
          </div>
        </div>

        <div className="segmented" role="group" aria-label="Chế độ luyện Shadowing">
          <button
            type="button"
            className={`segmented-btn${practiceMode === 'sentence' ? ' active' : ''}`}
            onClick={() => setPracticeMode('sentence')}
          >
            Luyện từng câu
          </button>
          <button
            type="button"
            className={`segmented-btn${practiceMode === 'full' ? ' active' : ''}`}
            onClick={() => setPracticeMode('full')}
          >
            Luyện cả bài
          </button>
        </div>
      </div>

      {material.status !== 'ready' ? (
        <div className="card stack-md">
          {material.status === 'failed' ? (
            <div className="alert alert-danger" role="alert">
              <span>{material.error_message || 'Xử lý bài mẫu thất bại.'}</span>
            </div>
          ) : (
            <div className="alert alert-info" role="status">
              <span>Bài mẫu đang được xử lý ({material.status})...</span>
            </div>
          )}
        </div>
      ) : (
        <>
          {(() => {
            const activeSentence =
              material.sentences.find((s) => s.index === selectedSentenceIdx) ??
              material.sentences[0] ??
              null;

            return (
              <div className="shadowing-workspace" data-testid="shadowing-workspace">
                <ShadowingPlayer
                  materialId={material.id}
                  sentences={material.sentences}
                  practiceMode={practiceMode}
                  selectedIndex={selectedSentenceIdx}
                  onSelectSentence={setSelectedSentenceIdx}
                  blindMode={blindMode}
                  onToggleBlindMode={setBlindMode}
                  onUpdateSentence={handleUpdateSentence}
                  audioRef={refAudioRef}
                />

                <section className="card stack-md shadowing-recorder-panel">
                  <div className="shadowing-recorder-head">
                    <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Thu âm nhại &amp; Chấm điểm</h2>
                    <span className="badge badge-active-target">
                      {practiceMode === 'sentence'
                        ? `Đang chọn: Câu #${selectedSentenceIdx + 1}`
                        : 'Cả bài mẫu'}
                    </span>
                  </div>

                  <div
                    data-testid="active-practice-prompt"
                    className={`shadowing-active-prompt${blindMode ? ' blind-mode' : ''}`}
                  >
                    {practiceMode === 'sentence' ? (
                      <>
                        <span className="shadowing-prompt-label">
                          Câu #{selectedSentenceIdx + 1}
                        </span>
                        <p className="shadowing-prompt-text">
                          {activeSentence?.text || 'Chưa có câu mẫu.'}
                        </p>
                      </>
                    ) : (
                      <>
                        <span className="shadowing-prompt-label">Toàn bộ bài mẫu</span>
                        <p className="shadowing-prompt-text">
                          Cả bài mẫu ({material.sentences.length} câu)
                        </p>
                      </>
                    )}
                  </div>

                  <AudioRecorder
                    compact
                    onRecordingComplete={(file) => {
                      setRecordedFile(file);
                      setAttemptError(null);
                    }}
                    disabled={submittingAttempt}
                    maxDurationSec={360}
                    warnDurationSec={180}
                  />

                  <div className="shadowing-recorder-settings">
                    <div className="field">
                      <span className="field-label">Ngôn ngữ phản hồi</span>
                      <div className="radio-group">
                        <label
                          className={`radio-pill${feedbackLanguage === 'vi' ? ' selected' : ''}`}
                        >
                          <input
                            type="radio"
                            name="shadowing_feedback_lang"
                            value="vi"
                            checked={feedbackLanguage === 'vi'}
                            onChange={() => setFeedbackLanguage('vi')}
                            disabled={submittingAttempt}
                          />
                          <span>Tiếng Việt</span>
                        </label>
                        <label
                          className={`radio-pill${feedbackLanguage === 'en' ? ' selected' : ''}`}
                        >
                          <input
                            type="radio"
                            name="shadowing_feedback_lang"
                            value="en"
                            checked={feedbackLanguage === 'en'}
                            onChange={() => setFeedbackLanguage('en')}
                            disabled={submittingAttempt}
                          />
                          <span>English</span>
                        </label>
                      </div>
                    </div>

                    <div className="field">
                      <label className="field-label" htmlFor="shadowing-llm-select">
                        Model AI chấm điểm (Ollama)
                      </label>
                      <select
                        id="shadowing-llm-select"
                        className="select-input"
                        value={llmModel}
                        onChange={(e) => setLlmModel(e.target.value)}
                        disabled={submittingAttempt}
                      >
                        {modelOptions.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <button
                    type="button"
                    className="btn btn-primary"
                    style={{ width: '100%' }}
                    onClick={handleSubmitAttempt}
                    disabled={!recordedFile || submittingAttempt}
                  >
                    {submittingAttempt ? 'Đang chấm điểm...' : 'Chấm điểm Shadowing'}
                  </button>

                  {attemptStatus && (
                    <div className="alert alert-info" role="status">
                      <span>{attemptStatusLabel(attemptStatus)}</span>
                    </div>
                  )}

                  {attemptError && (
                    <div className="alert alert-danger" role="alert">
                      <span>{attemptError}</span>
                    </div>
                  )}
                </section>
              </div>
            );
          })()}

          {selectedAttempt && selectedAttempt.status === 'completed' && (
            <ShadowingResultPanel
              attempt={selectedAttempt}
              onPlayReference={handlePlayReference}
            />
          )}

          {attempts.length > 0 && (
            <section className="card stack-md">
              <h2 style={{ margin: 0, fontSize: '1.1rem' }}>
                Lịch sử các lần nhại ({attempts.length})
              </h2>
              <div className="stack-md">
                {attempts.map((item) => {
                  const isActive = selectedAttempt?.id === item.id;
                  return (
                    <div key={item.id} className="history-row">
                      <div>
                        <div style={{ fontWeight: 600 }}>
                          {item.sentence_index !== null
                            ? `Câu #${item.sentence_index + 1}`
                            : 'Cả bài'}
                          : {item.reference_text}
                        </div>
                        <div className="history-meta">
                          <span>{new Date(item.created_at).toLocaleString('vi-VN')}</span>
                          {item.duration_sec !== null && (
                            <span>{item.duration_sec.toFixed(1)}s</span>
                          )}
                        </div>
                      </div>

                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        {isActive ? (
                          <span className="badge badge-source">Đang xem</span>
                        ) : (
                          item.score_overall !== null && (
                            <span className="score-pill">{item.score_overall}/100</span>
                          )
                        )}
                        {!isActive && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleSelectHistoryAttempt(item.id)}
                          >
                            Xem kết quả
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => handleDeleteAttempt(item.id)}
                        >
                          Xóa lần này
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
