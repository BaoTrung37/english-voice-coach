import { useEffect, useRef, useState } from 'react';

const DEFAULT_MAX_DURATION_SEC = 15 * 60; // 15 minutes
const DEFAULT_WARN_DURATION_SEC = 5 * 60; // 5 minutes

interface AudioRecorderProps {
  onRecordingComplete: (file: File | null) => void;
  disabled?: boolean;
  maxDurationSec?: number;
  warnDurationSec?: number;
  compact?: boolean;
}

function formatSeconds(sec: number): string {
  const mins = Math.floor(sec / 60);
  const secs = sec % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function pickSupportedMimeType(): string {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return '';
  }
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/ogg;codecs=opus',
    'audio/mp4',
  ];
  return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || '';
}

function extensionForMime(mimeType: string): string {
  if (mimeType.includes('ogg')) return 'ogg';
  if (mimeType.includes('mp4')) return 'm4a';
  if (mimeType.includes('wav')) return 'wav';
  return 'webm';
}

export function AudioRecorder({
  onRecordingComplete,
  disabled = false,
  maxDurationSec = DEFAULT_MAX_DURATION_SEC,
  warnDurationSec = DEFAULT_WARN_DURATION_SEC,
  compact = false,
}: AudioRecorderProps) {
  const [isRecording, setIsRecording] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const cleanupRecordingResources = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (animFrameRef.current !== null) {
      window.cancelAnimationFrame(animFrameRef.current);
      animFrameRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => undefined);
      audioCtxRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      cleanupRecordingResources();
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const drawWaveform = (analyser: AnalyserNode) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const bufferLength = analyser.fftSize;
    const dataArray = new Uint8Array(bufferLength);

    const renderFrame = () => {
      analyser.getByteTimeDomainData(dataArray);
      ctx.fillStyle = '#0f172a';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      ctx.lineWidth = 2;
      ctx.strokeStyle = '#38bdf8';
      ctx.beginPath();

      const sliceWidth = canvas.width / bufferLength;
      let x = 0;
      for (let i = 0; i < bufferLength; i += 1) {
        const v = dataArray[i] / 128.0;
        const y = (v * canvas.height) / 2;
        if (i === 0) {
          ctx.moveTo(x, y);
        } else {
          ctx.lineTo(x, y);
        }
        x += sliceWidth;
      }
      ctx.lineTo(canvas.width, canvas.height / 2);
      ctx.stroke();

      animFrameRef.current = window.requestAnimationFrame(renderFrame);
    };

    renderFrame();
  };

  const stopRecording = () => {
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== 'inactive') {
      recorder.stop();
    }
    setIsRecording(false);
    cleanupRecordingResources();
  };

  const startRecording = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('Trình duyệt hiện tại không hỗ trợ thu âm trực tiếp. Vui lòng dùng tab Tải file ghi âm.');
      return;
    }

    try {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        setPreviewUrl(null);
      }
      onRecordingComplete(null);

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      const mimeType = pickSupportedMimeType();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      chunksRef.current = [];

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };

      recorder.onstop = () => {
        const finalMime = recorder.mimeType || mimeType || 'audio/webm';
        const blob = new Blob(chunksRef.current, { type: finalMime });
        const ext = extensionForMime(finalMime);
        const file = new File([blob], `recording-${Date.now()}.${ext}`, { type: finalMime });
        const url = URL.createObjectURL(blob);
        setPreviewUrl(url);
        onRecordingComplete(file);
      };

      // Setup WebAudio waveform visualizer when available
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (AudioCtx) {
        const audioCtx = new AudioCtx();
        audioCtxRef.current = audioCtx;
        const source = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 1024;
        source.connect(analyser);
        drawWaveform(analyser);
      }

      recorder.start(250);
      setElapsedSec(0);
      setIsRecording(true);

      timerRef.current = window.setInterval(() => {
        setElapsedSec((prev) => {
          const next = prev + 1;
          if (next >= maxDurationSec) {
            stopRecording();
            return maxDurationSec;
          }
          return next;
        });
      }, 1000);
    } catch (err) {
      cleanupRecordingResources();
      setError(
        err instanceof Error
          ? `Không thể truy cập micro: ${err.message}`
          : 'Không thể truy cập microphone.'
      );
    }
  };

  const resetRecording = () => {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
    }
    setElapsedSec(0);
    setError(null);
    onRecordingComplete(null);
  };

  const timerElement = (
    <div className="record-timer" aria-live="polite">
      {isRecording && <span className="record-pulse" aria-hidden="true" />}
      {formatSeconds(elapsedSec)} / {formatSeconds(maxDurationSec)}
    </div>
  );

  const actionControls = (
    <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', justifyContent: 'center' }}>
      {!isRecording && !previewUrl && (
        <button
          type="button"
          className={compact ? 'btn btn-primary btn-sm' : 'btn btn-primary'}
          onClick={startRecording}
          disabled={disabled}
        >
          Bắt đầu thu âm
        </button>
      )}

      {isRecording && (
        <button
          type="button"
          className={compact ? 'btn btn-danger btn-sm' : 'btn btn-danger'}
          onClick={stopRecording}
        >
          Dừng thu âm
        </button>
      )}

      {!isRecording && previewUrl && (
        <>
          <audio controls src={previewUrl} aria-label="Nghe thử đoạn vừa thu" />
          <button
            type="button"
            className={compact ? 'btn btn-secondary btn-sm' : 'btn btn-secondary'}
            onClick={resetRecording}
            disabled={disabled}
          >
            Thu lại
          </button>
        </>
      )}
    </div>
  );

  return (
    <div className={`recorder-box${compact ? ' compact' : ''}`}>
      {compact ? (
        <div className="recorder-compact-bar">
          {actionControls}
          {timerElement}
        </div>
      ) : (
        timerElement
      )}

      <canvas
        ref={canvasRef}
        className="waveform-canvas"
        width={600}
        height={compact ? 44 : 72}
        aria-label="Sóng âm thu trực tiếp"
      />

      {elapsedSec > warnDurationSec && (
        <div className="alert alert-warning" style={{ width: '100%' }}>
          <span>
            Bản thu đã vượt quá {Math.max(1, Math.floor(warnDurationSec / 60))} phút. Thời gian xử lý AI local cho file dài có thể lâu hơn bình thường.
          </span>
        </div>
      )}

      {error && (
        <div className="alert alert-danger" style={{ width: '100%' }}>
          <span>{error}</span>
        </div>
      )}

      {!compact && actionControls}
    </div>
  );
}
