import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from 'react';

const MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ['.mp3', '.wav', '.m4a', '.webm', '.ogg'];
const WARN_DURATION_SEC = 300;
const MAX_DURATION_SEC = 900;

interface AudioUploaderProps {
  selectedFile: File | null;
  onSelectFile: (file: File | null) => void;
  disabled?: boolean;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(sec: number): string {
  const mins = Math.floor(sec / 60);
  const secs = Math.round(sec % 60);
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function AudioUploader({
  selectedFile,
  onSelectFile,
  disabled = false,
}: AudioUploaderProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [durationSec, setDurationSec] = useState<number | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const handleFile = (file: File | null) => {
    setError(null);
    setWarning(null);
    setDurationSec(null);
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
    }

    if (!file) {
      onSelectFile(null);
      return;
    }

    const lowerName = file.name.toLowerCase();
    const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => lowerName.endsWith(ext));
    if (!hasAllowedExt) {
      setError('Định dạng không hỗ trợ. Vui lòng chọn file .mp3, .wav, .m4a, .webm hoặc .ogg.');
      onSelectFile(null);
      return;
    }

    if (file.size > MAX_FILE_SIZE_BYTES) {
      setError('File vượt quá giới hạn 50 MB. Vui lòng chọn file nhỏ hơn.');
      onSelectFile(null);
      return;
    }

    if (file.size === 0) {
      setError('File âm thanh rỗng. Vui lòng chọn file hợp lệ.');
      onSelectFile(null);
      return;
    }

    onSelectFile(file);

    if (typeof URL.createObjectURL === 'function') {
      const objectUrl = URL.createObjectURL(file);
      setPreviewUrl(objectUrl);

      const probe = document.createElement('audio');
      probe.preload = 'metadata';
      probe.src = objectUrl;
      probe.onloadedmetadata = () => {
        if (Number.isFinite(probe.duration) && probe.duration > 0) {
          setDurationSec(probe.duration);
          if (probe.duration > MAX_DURATION_SEC) {
            setError('Audio vượt quá thời lượng tối đa 15 phút (900 giây).');
            onSelectFile(null);
          } else if (probe.duration > WARN_DURATION_SEC) {
            setWarning(
              'Audio dài hơn 5 phút — AI local có thể mất thêm thời gian để nhận diện và chấm điểm.'
            );
          }
        }
      };
    }
  };

  const onInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    handleFile(file);
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (disabled) return;
    const file = e.dataTransfer.files?.[0] ?? null;
    handleFile(file);
  };

  return (
    <div className="stack-md">
      <div
        className={`dropzone${isDragging ? ' dragging' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={onDrop}
      >
        <input
          ref={inputRef}
          type="file"
          data-testid="audio-file-input"
          accept=".mp3,.wav,.m4a,.webm,.ogg,audio/*"
          style={{ display: 'none' }}
          onChange={onInputChange}
          disabled={disabled}
        />

        <div className="stack-md" style={{ alignItems: 'center' }}>
          <div style={{ fontWeight: 600 }}>
            Kéo thả file audio vào đây hoặc chọn từ máy
          </div>
          <div style={{ fontSize: '0.86rem', color: 'var(--text-subtle)' }}>
            Hỗ trợ .mp3, .wav, .m4a, .webm, .ogg • Tối đa 50MB &amp; 15 phút
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => inputRef.current?.click()}
            disabled={disabled}
          >
            Chọn file từ máy
          </button>
        </div>
      </div>

      {error && (
        <div className="alert alert-danger" role="alert">
          <span>{error}</span>
        </div>
      )}

      {warning && (
        <div className="alert alert-warning" role="status">
          <span>{warning}</span>
        </div>
      )}

      {selectedFile && !error && (
        <div className="history-row">
          <div>
            <div style={{ fontWeight: 600 }}>{selectedFile.name}</div>
            <div className="history-meta">
              <span>{formatFileSize(selectedFile.size)}</span>
              {durationSec !== null && <span>Thời lượng: {formatDuration(durationSec)}</span>}
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            {previewUrl && <audio controls src={previewUrl} style={{ height: '36px' }} />}
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => {
                if (inputRef.current) inputRef.current.value = '';
                handleFile(null);
              }}
              disabled={disabled}
            >
              Bỏ chọn
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
