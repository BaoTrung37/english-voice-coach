import { useEffect, useRef, useState } from 'react';
import { getMaterialAudioUrl } from '../api/shadowingClient';
import type { ShadowingSentence } from '../types/shadowing';

const SPEED_OPTIONS = [0.75, 0.85, 1.0, 1.15, 1.25] as const;

interface ShadowingPlayerProps {
  materialId: string;
  sentences: ShadowingSentence[];
  practiceMode: 'sentence' | 'full';
  selectedIndex: number;
  onSelectSentence: (index: number) => void;
  blindMode: boolean;
  onToggleBlindMode: (blind: boolean) => void;
  onUpdateSentence: (sentenceIndex: number, text: string) => Promise<void>;
  audioRef?: React.RefObject<HTMLAudioElement>;
}

function formatTime(sec: number): string {
  if (!Number.isFinite(sec)) return '00:00';
  const total = Math.max(0, Math.floor(sec));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function ShadowingPlayer({
  materialId,
  sentences,
  practiceMode,
  selectedIndex,
  onSelectSentence,
  blindMode,
  onToggleBlindMode,
  onUpdateSentence,
  audioRef: externalAudioRef,
}: ShadowingPlayerProps) {
  const internalAudioRef = useRef<HTMLAudioElement | null>(null);
  const effectiveAudioRef = externalAudioRef ?? internalAudioRef;

  const [speed, setSpeed] = useState<number>(1.0);
  const [loopSentence, setLoopSentence] = useState<boolean>(false);
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [editingText, setEditingText] = useState<string>('');
  const [savingEdit, setSavingEdit] = useState<boolean>(false);

  const activeSentence = sentences.find((s) => s.index === selectedIndex) ?? sentences[0] ?? null;

  useEffect(() => {
    if (effectiveAudioRef.current) {
      effectiveAudioRef.current.playbackRate = speed;
    }
  }, [speed, effectiveAudioRef]);

  const handleSpeedChange = (nextSpeed: number) => {
    setSpeed(nextSpeed);
    if (effectiveAudioRef.current) {
      effectiveAudioRef.current.playbackRate = nextSpeed;
    }
  };

  const playFrom = (seconds: number) => {
    const audio = effectiveAudioRef.current;
    if (!audio) return;
    audio.currentTime = Math.max(0, seconds);
    audio.playbackRate = speed;
    if (typeof audio.play === 'function') {
      audio.play().catch(() => undefined);
    }
  };

  const handlePlayCurrent = () => {
    if (practiceMode === 'sentence' && activeSentence) {
      playFrom(activeSentence.start);
    } else {
      playFrom(0);
    }
  };

  const handleTimeUpdate = () => {
    const audio = effectiveAudioRef.current;
    if (!audio || practiceMode !== 'sentence' || !activeSentence) return;

    if (audio.currentTime >= activeSentence.end) {
      if (loopSentence) {
        audio.currentTime = activeSentence.start;
        if (typeof audio.play === 'function') {
          audio.play().catch(() => undefined);
        }
      } else {
        audio.pause();
      }
    }
  };

  const handleSelectAndPlay = (sentence: ShadowingSentence) => {
    onSelectSentence(sentence.index);
    playFrom(sentence.start);
  };

  const handlePrevSentence = () => {
    const currentPos = sentences.findIndex((s) => s.index === selectedIndex);
    if (currentPos > 0) {
      handleSelectAndPlay(sentences[currentPos - 1]);
    }
  };

  const handleNextSentence = () => {
    const currentPos = sentences.findIndex((s) => s.index === selectedIndex);
    if (currentPos >= 0 && currentPos < sentences.length - 1) {
      handleSelectAndPlay(sentences[currentPos + 1]);
    }
  };

  const startEditing = (sentence: ShadowingSentence) => {
    setEditingIndex(sentence.index);
    setEditingText(sentence.text);
  };

  const handleSaveEdit = async (sentenceIndex: number) => {
    const trimmed = editingText.trim();
    if (!trimmed) return;
    setSavingEdit(true);
    try {
      await onUpdateSentence(sentenceIndex, trimmed);
      setEditingIndex(null);
    } finally {
      setSavingEdit(false);
    }
  };

  const currentPos = sentences.findIndex((s) => s.index === selectedIndex);

  return (
    <section className="card stack-md">
      <div className="shadowing-controls-bar">
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-primary btn-sm" onClick={handlePlayCurrent}>
            {practiceMode === 'sentence' && activeSentence
              ? `▶ Nghe câu #${activeSentence.index + 1}`
              : '▶ Nghe cả bài'}
          </button>

          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handlePrevSentence}
            disabled={currentPos <= 0}
          >
            ← Câu trước
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleNextSentence}
            disabled={currentPos < 0 || currentPos >= sentences.length - 1}
          >
            Câu sau →
          </button>

          <button
            type="button"
            className={`btn btn-sm ${loopSentence ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setLoopSentence((prev) => !prev)}
            aria-pressed={loopSentence}
          >
            ⟳ Lặp câu: {loopSentence ? 'BẬT' : 'TẮT'}
          </button>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
          <div className="speed-group" aria-label="Tốc độ phát">
            <span style={{ fontSize: '0.84rem', color: 'var(--text-muted)', marginRight: '4px' }}>
              Tốc độ:
            </span>
            {SPEED_OPTIONS.map((rate) => {
              const label = `${rate.toFixed(rate % 1 === 0 ? 1 : 2).replace(/0$/, '')}x`;
              return (
                <button
                  key={rate}
                  type="button"
                  className={`btn btn-sm ${speed === rate ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => handleSpeedChange(rate)}
                >
                  {label}
                </button>
              );
            })}
          </div>

          <label className="radio-pill" style={{ padding: '5px 10px' }}>
            <input
              type="checkbox"
              checked={blindMode}
              onChange={(e) => onToggleBlindMode(e.target.checked)}
            />
            <span>Ẩn chữ (Blind)</span>
          </label>
        </div>
      </div>

      <audio
        ref={effectiveAudioRef}
        data-testid="shadowing-ref-audio"
        controls
        preload="metadata"
        src={getMaterialAudioUrl(materialId)}
        onTimeUpdate={handleTimeUpdate}
        style={{ width: '100%' }}
      />

      <div
        data-testid="sentence-list"
        className={`sentence-list${blindMode ? ' blind-mode' : ''}`}
      >
        {sentences.length === 0 ? (
          <div style={{ color: 'var(--text-subtle)' }}>Chưa có danh sách câu mẫu.</div>
        ) : (
          sentences.map((sentence) => {
            const isSelected = sentence.index === selectedIndex && practiceMode === 'sentence';
            const isEditing = editingIndex === sentence.index;

            return (
              <div
                key={sentence.index}
                className={`sentence-item${isSelected ? ' active' : ''}`}
              >
                <div className="sentence-item-head">
                  <button
                    type="button"
                    className="sentence-select-btn"
                    onClick={() => handleSelectAndPlay(sentence)}
                  >
                    <span className="sentence-index">#{sentence.index + 1}</span>
                    <span className="sentence-text">{sentence.text}</span>
                  </button>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span className="sentence-time">
                      {formatTime(sentence.start)} – {formatTime(sentence.end)}
                    </span>
                    {!isEditing && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => startEditing(sentence)}
                      >
                        Sửa câu #{sentence.index + 1}
                      </button>
                    )}
                  </div>
                </div>

                {isEditing && (
                  <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                    <input
                      type="text"
                      className="text-input"
                      style={{ flex: 1 }}
                      value={editingText}
                      onChange={(e) => setEditingText(e.target.value)}
                      disabled={savingEdit}
                      aria-label={`Nội dung câu #${sentence.index + 1}`}
                    />
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => handleSaveEdit(sentence.index)}
                      disabled={savingEdit || !editingText.trim()}
                    >
                      {savingEdit ? 'Đang lưu...' : 'Lưu câu'}
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setEditingIndex(null)}
                      disabled={savingEdit}
                    >
                      Hủy
                    </button>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
