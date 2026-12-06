import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  createAudioMaterial,
  createTextMaterial,
  createYouTubeMaterial,
  deleteMaterial,
  getMaterial,
  listMaterials,
} from '../api/shadowingClient';
import type { HealthResponse } from '../types/evaluation';
import type {
  ShadowingMaterialListItem,
  ShadowingMaterialStatus,
  ShadowingSourceType,
  ShadowingVoiceId,
} from '../types/shadowing';

interface ShadowingLibraryPageProps {
  health?: HealthResponse | null;
}

const POLL_INTERVAL_MS = 1200;
const MAX_TEXT_WORDS = 600;
const MAX_TEXT_CHARS = 4000;
const MAX_AUDIO_BYTES = 50 * 1024 * 1024;
const ALLOWED_AUDIO_EXTS = new Set(['mp3', 'wav', 'm4a', 'webm', 'ogg']);

const VOICE_OPTIONS: { id: ShadowingVoiceId; label: string }[] = [
  { id: 'af_heart', label: 'US Nữ — Heart (Mặc định)' },
  { id: 'am_michael', label: 'US Nam — Michael' },
  { id: 'bf_emma', label: 'UK Nữ — Emma' },
  { id: 'bm_george', label: 'UK Nam — George' },
];

function formatDuration(sec: number | null): string {
  if (sec === null || !Number.isFinite(sec)) return '--:--';
  const total = Math.max(0, Math.round(sec));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function parseTimeToSeconds(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^\d+(\.\d+)?$/.test(trimmed)) {
    return Number(trimmed);
  }
  const parts = trimmed.split(':').map((p) => p.trim());
  if (parts.length === 2 && parts.every((p) => /^\d+(\.\d+)?$/.test(p))) {
    return Number(parts[0]) * 60 + Number(parts[1]);
  }
  return Number.NaN;
}

function isValidYouTubeUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl.trim());
    const host = parsed.hostname.toLowerCase();
    return (
      host === 'youtube.com' ||
      host === 'www.youtube.com' ||
      host === 'm.youtube.com' ||
      host === 'youtu.be'
    );
  } catch {
    return false;
  }
}

function sourceLabel(sourceType: ShadowingSourceType): string {
  switch (sourceType) {
    case 'youtube':
      return 'YouTube';
    case 'text':
      return 'Đoạn văn';
    case 'audio':
      return 'File Audio';
  }
}

function materialStatusLabel(status: ShadowingMaterialStatus): string {
  switch (status) {
    case 'queued':
      return 'Đang xếp hàng...';
    case 'downloading':
      return 'Đang tải audio YouTube...';
    case 'synthesizing':
      return 'Đang tổng hợp giọng đọc mẫu...';
    case 'converting':
      return 'Đang chuẩn hóa audio...';
    case 'transcribing':
      return 'Đang tách câu & timestamp (Whisper)...';
    case 'ready':
      return 'Sẵn sàng';
    case 'failed':
      return 'Thất bại';
  }
}

export function ShadowingLibraryPage({ health }: ShadowingLibraryPageProps) {
  const navigate = useNavigate();
  const [sourceTab, setSourceTab] = useState<ShadowingSourceType>('youtube');

  // YouTube fields
  const [youtubeUrl, setYoutubeUrl] = useState('');
  const [startSecInput, setStartSecInput] = useState('0');
  const [endSecInput, setEndSecInput] = useState('');

  // Text fields
  const [textInput, setTextInput] = useState('');
  const [voiceId, setVoiceId] = useState<ShadowingVoiceId>('af_heart');

  // Audio upload fields
  const [audioFile, setAudioFile] = useState<File | null>(null);

  // Shared title & status
  const [title, setTitle] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [activeJobStatus, setActiveJobStatus] = useState<ShadowingMaterialStatus | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  // Library list
  const [materials, setMaterials] = useState<ShadowingMaterialListItem[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const pollRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  const clearPoll = () => {
    if (pollRef.current !== null) {
      window.clearTimeout(pollRef.current);
      pollRef.current = null;
    }
  };

  const refreshLibrary = async () => {
    setListError(null);
    try {
      const items = await listMaterials();
      if (mountedRef.current) {
        setMaterials(items);
      }
    } catch (err) {
      if (mountedRef.current) {
        setListError(
          err instanceof Error ? err.message : 'Không thể tải danh sách bài mẫu Shadowing.'
        );
      }
    } finally {
      if (mountedRef.current) {
        setLoadingList(false);
      }
    }
  };

  useEffect(() => {
    mountedRef.current = true;
    refreshLibrary();
    return () => {
      mountedRef.current = false;
      clearPoll();
    };
  }, []);

  const wordCount = textInput.trim() ? textInput.trim().split(/\s+/).length : 0;

  const schedulePoll = (id: string) => {
    clearPoll();
    pollRef.current = window.setTimeout(async () => {
      try {
        const record = await getMaterial(id);
        if (!mountedRef.current) return;
        setActiveJobStatus(record.status);
        if (record.status === 'ready') {
          setSubmitting(false);
          setActiveJobStatus(null);
          navigate(`/shadowing/${record.id}`);
          return;
        }
        if (record.status === 'failed') {
          setSubmitting(false);
          setActiveJobStatus(null);
          setFormError(record.error_message || 'Tạo bài mẫu Shadowing thất bại.');
          refreshLibrary();
          return;
        }
        schedulePoll(id);
      } catch (err) {
        if (!mountedRef.current) return;
        setSubmitting(false);
        setActiveJobStatus(null);
        setFormError(err instanceof Error ? err.message : 'Lỗi khi kiểm tra tiến trình tạo bài mẫu.');
      }
    }, POLL_INTERVAL_MS);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    const trimmedTitle = title.trim() || undefined;

    try {
      let createdStatus: ShadowingMaterialStatus;
      let createdId: string;

      if (sourceTab === 'youtube') {
        if (!youtubeUrl.trim() || !isValidYouTubeUrl(youtubeUrl)) {
          setFormError(
            'Vui lòng nhập link YouTube hợp lệ (youtube.com/watch?v=..., youtu.be/..., hoặc youtube.com/shorts/...).'
          );
          return;
        }
        const startSec = parseTimeToSeconds(startSecInput) ?? 0;
        const endSec = parseTimeToSeconds(endSecInput);
        if (Number.isNaN(startSec) || startSec < 0) {
          setFormError('Mốc bắt đầu không hợp lệ (nhập số giây hoặc mm:ss).');
          return;
        }
        if (endSec !== null && (Number.isNaN(endSec) || endSec <= startSec)) {
          setFormError('Mốc kết thúc phải lớn hơn mốc bắt đầu.');
          return;
        }

        setSubmitting(true);
        const created = await createYouTubeMaterial({
          url: youtubeUrl.trim(),
          start_sec: startSec,
          end_sec: endSec,
          title: trimmedTitle,
        });
        createdId = created.id;
        createdStatus = created.status;
      } else if (sourceTab === 'text') {
        if (!textInput.trim()) {
          setFormError('Vui lòng nhập đoạn văn tiếng Anh.');
          return;
        }
        if (wordCount > MAX_TEXT_WORDS) {
          setFormError(`Đoạn văn vượt quá giới hạn tối đa ${MAX_TEXT_WORDS} từ (hiện tại ${wordCount} từ).`);
          return;
        }
        if (textInput.length > MAX_TEXT_CHARS) {
          setFormError(`Đoạn văn vượt quá giới hạn tối đa ${MAX_TEXT_CHARS} ký tự.`);
          return;
        }

        setSubmitting(true);
        const created = await createTextMaterial({
          text: textInput.trim(),
          voice_id: voiceId,
          title: trimmedTitle,
        });
        createdId = created.id;
        createdStatus = created.status;
      } else {
        if (!audioFile) {
          setFormError('Vui lòng chọn một file audio mẫu (.mp3, .wav, .m4a, .webm, .ogg).');
          return;
        }
        const ext = audioFile.name.split('.').pop()?.toLowerCase() || '';
        if (!ALLOWED_AUDIO_EXTS.has(ext)) {
          setFormError('Định dạng file không hỗ trợ. Chọn .mp3, .wav, .m4a, .webm hoặc .ogg.');
          return;
        }
        if (audioFile.size > MAX_AUDIO_BYTES) {
          setFormError('File audio vượt quá giới hạn 50 MB.');
          return;
        }

        const formData = new FormData();
        formData.append('file', audioFile);
        if (trimmedTitle) {
          formData.append('title', trimmedTitle);
        }
        setSubmitting(true);
        const created = await createAudioMaterial(formData);
        createdId = created.id;
        createdStatus = created.status;
      }

      if (createdStatus === 'ready') {
        setSubmitting(false);
        navigate(`/shadowing/${createdId}`);
        return;
      }
      setActiveJobStatus(createdStatus);
      schedulePoll(createdId);
    } catch (err) {
      setSubmitting(false);
      setActiveJobStatus(null);
      setFormError(err instanceof Error ? err.message : 'Không thể tạo bài mẫu Shadowing.');
    }
  };

  const handleDelete = async (id: string) => {
    setDeletingId(id);
    setListError(null);
    try {
      await deleteMaterial(id);
      setMaterials((prev) => prev.filter((item) => item.id !== id));
    } catch (err) {
      setListError(err instanceof Error ? err.message : 'Không thể xóa bài mẫu.');
    } finally {
      setDeletingId(null);
    }
  };

  const switchTab = (tab: ShadowingSourceType) => {
    if (submitting) return;
    setSourceTab(tab);
    setFormError(null);
  };

  return (
    <div className="stack-lg">
      <div>
        <h1 style={{ margin: '0 0 6px', fontSize: '1.55rem' }}>Luyện Shadowing Tiếng Anh</h1>
        <p style={{ margin: 0, color: 'var(--text-muted)' }}>
          Tạo bài mẫu từ YouTube, đoạn văn bản hoặc file audio có sẵn — nghe theo từng câu, thu âm
          nhại và đối chiếu phát âm từng từ 100% local.
        </p>
      </div>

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
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>Tạo bài mẫu Shadowing mới</h2>

          <div className="segmented" role="tablist" aria-label="Nguồn bài mẫu Shadowing">
            <button
              type="button"
              className={`segmented-btn${sourceTab === 'youtube' ? ' active' : ''}`}
              onClick={() => switchTab('youtube')}
              disabled={submitting}
            >
              Link YouTube
            </button>
            <button
              type="button"
              className={`segmented-btn${sourceTab === 'text' ? ' active' : ''}`}
              onClick={() => switchTab('text')}
              disabled={submitting}
            >
              Đoạn văn tiếng Anh
            </button>
            <button
              type="button"
              className={`segmented-btn${sourceTab === 'audio' ? ' active' : ''}`}
              onClick={() => switchTab('audio')}
              disabled={submitting}
            >
              Tải file Audio
            </button>
          </div>
        </div>

        <form className="stack-md" onSubmit={handleSubmit}>
          {sourceTab === 'youtube' && (
            <div className="stack-md">
              {health?.yt_dlp_available === false && (
                <div className="alert alert-warning">
                  <span>
                    Chưa phát hiện <code>yt-dlp</code> trên hệ thống. Chạy <code>./setup.sh</code>{' '}
                    hoặc dùng tab Đoạn văn / File Audio.
                  </span>
                </div>
              )}

              <div className="field">
                <label className="field-label" htmlFor="shadowing-yt-url">
                  URL YouTube
                </label>
                <input
                  id="shadowing-yt-url"
                  type="url"
                  className="text-input"
                  placeholder="https://www.youtube.com/watch?v=... hoặc https://youtu.be/..."
                  value={youtubeUrl}
                  onChange={(e) => setYoutubeUrl(e.target.value)}
                  disabled={submitting}
                />
              </div>

              <div className="form-grid">
                <div className="field">
                  <label className="field-label" htmlFor="shadowing-yt-start">
                    Từ giây (ví dụ 0 hoặc 00:15)
                  </label>
                  <input
                    id="shadowing-yt-start"
                    type="text"
                    className="text-input"
                    placeholder="0"
                    value={startSecInput}
                    onChange={(e) => setStartSecInput(e.target.value)}
                    disabled={submitting}
                  />
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="shadowing-yt-end">
                    Đến giây (tùy chọn — tối đa 3 phút/lượt)
                  </label>
                  <input
                    id="shadowing-yt-end"
                    type="text"
                    className="text-input"
                    placeholder="Bỏ trống để tự cắt tối đa 180s"
                    value={endSecInput}
                    onChange={(e) => setEndSecInput(e.target.value)}
                    disabled={submitting}
                  />
                </div>
              </div>
            </div>
          )}

          {sourceTab === 'text' && (
            <div className="stack-md">
              {health?.tts_engine && (
                <div className="alert alert-info">
                  <span>
                    Công cụ đọc mẫu:{' '}
                    <strong>
                      {health.tts_engine === 'kokoro'
                        ? 'Kokoro Neural TTS (local)'
                        : health.tts_engine === 'macos_say'
                          ? 'macOS say (fallback)'
                          : 'Chưa sẵn sàng'}
                    </strong>
                  </span>
                </div>
              )}

              <div className="field">
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '8px',
                  }}
                >
                  <label className="field-label" htmlFor="shadowing-text-input">
                    Đoạn văn tiếng Anh
                  </label>
                  <span
                    style={{
                      fontSize: '0.82rem',
                      color:
                        wordCount > MAX_TEXT_WORDS || textInput.length > MAX_TEXT_CHARS
                          ? 'var(--danger)'
                          : 'var(--text-subtle)',
                    }}
                  >
                    {wordCount}/{MAX_TEXT_WORDS} · {textInput.length}/{MAX_TEXT_CHARS} ký tự
                  </span>
                </div>
                <textarea
                  id="shadowing-text-input"
                  className="textarea-input"
                  rows={5}
                  placeholder="Dán đoạn văn tiếng Anh vào đây..."
                  value={textInput}
                  onChange={(e) => setTextInput(e.target.value)}
                  disabled={submitting}
                />
              </div>

              <div className="field" style={{ maxWidth: '340px' }}>
                <label className="field-label" htmlFor="shadowing-voice-select">
                  Giọng đọc mẫu
                </label>
                <select
                  id="shadowing-voice-select"
                  className="select-input"
                  value={voiceId}
                  onChange={(e) => setVoiceId(e.target.value as ShadowingVoiceId)}
                  disabled={submitting}
                >
                  {VOICE_OPTIONS.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          {sourceTab === 'audio' && (
            <div className="field">
              <label className="field-label" htmlFor="shadowing-audio-file">
                Chọn file audio mẫu (.mp3, .wav, .m4a, .webm, .ogg — tối đa 50 MB / 5 phút)
              </label>
              <input
                id="shadowing-audio-file"
                type="file"
                accept=".mp3,.wav,.m4a,.webm,.ogg,audio/*"
                className="text-input"
                onChange={(e) => setAudioFile(e.target.files?.[0] ?? null)}
                disabled={submitting}
              />
              {audioFile && (
                <div style={{ fontSize: '0.86rem', color: 'var(--text-muted)' }}>
                  Đã chọn: <strong>{audioFile.name}</strong> (
                  {(audioFile.size / (1024 * 1024)).toFixed(2)} MB)
                </div>
              )}
            </div>
          )}

          <div className="form-grid" style={{ alignItems: 'end' }}>
            <div className="field">
              <label className="field-label" htmlFor="shadowing-title">
                Tiêu đề (tùy chọn)
              </label>
              <input
                id="shadowing-title"
                type="text"
                className="text-input"
                placeholder="Ví dụ: Tech Lead Standup Tips"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                disabled={submitting}
              />
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? 'Đang xử lý...' : 'Tạo bài mẫu Shadowing'}
              </button>
            </div>
          </div>

          {activeJobStatus && (
            <div className="alert alert-info" role="status">
              <span>{materialStatusLabel(activeJobStatus)}</span>
            </div>
          )}

          {formError && (
            <div className="alert alert-danger" role="alert">
              <span>{formError}</span>
            </div>
          )}
        </form>
      </section>

      <section className="card stack-md">
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
          }}
        >
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>
            Thư viện bài mẫu của bạn ({materials.length})
          </h2>
        </div>

        {listError && (
          <div className="alert alert-danger" role="alert">
            <span>{listError}</span>
          </div>
        )}

        {loadingList ? (
          <div style={{ color: 'var(--text-subtle)' }}>Đang tải thư viện bài mẫu...</div>
        ) : materials.length === 0 ? (
          <div style={{ color: 'var(--text-subtle)', padding: '8px 0' }}>
            Chưa có bài mẫu nào. Hãy dán link YouTube, nhập đoạn văn hoặc tải file audio ở trên.
          </div>
        ) : (
          <div className="stack-md">
            {materials.map((item) => (
              <div key={item.id} className="history-row">
                <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <span style={{ fontWeight: 700, fontSize: '1rem' }}>{item.title}</span>
                    <span className="badge badge-source">{sourceLabel(item.source_type)}</span>
                    {item.was_trimmed && <span className="badge badge-trimmed">Cắt 3 phút</span>}
                  </div>
                  <div className="history-meta">
                    <span>{formatDuration(item.duration_sec)}</span>
                    <span>{item.sentence_count} câu</span>
                    {item.ref_wpm !== null && <span>{Math.round(item.ref_wpm)} WPM</span>}
                    <span>
                      {item.best_score !== null
                        ? `Best: ${item.best_score}/100`
                        : 'Chưa luyện'}
                    </span>
                    {item.attempt_count > 0 && <span>{item.attempt_count} lượt</span>}
                    {item.status !== 'ready' && (
                      <span>Trạng thái: {materialStatusLabel(item.status)}</span>
                    )}
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Link to={`/shadowing/${item.id}`} className="btn btn-primary btn-sm">
                    Luyện ngay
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
