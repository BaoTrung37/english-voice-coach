import type { GrammarIssue, LowConfidenceWord, WordItem } from '../types/evaluation';

interface InteractiveTranscriptProps {
  words: WordItem[];
  transcriptText: string | null;
  lowConfidenceWords: LowConfidenceWord[];
  grammarIssues: GrammarIssue[];
  currentTime: number;
  onSeek: (seconds: number) => void;
}

function normalizeToken(token: string): string {
  return token.toLowerCase().replace(/^[^\w']+|[^\w']+$/g, '');
}

export function InteractiveTranscript({
  words,
  transcriptText,
  lowConfidenceWords,
  grammarIssues,
  currentTime,
  onSeek,
}: InteractiveTranscriptProps) {
  const lowConfTimestamps = new Set(
    lowConfidenceWords.map((w) => `${normalizeToken(w.word)}@${w.start.toFixed(2)}`)
  );
  const lowConfWordSet = new Set(lowConfidenceWords.map((w) => normalizeToken(w.word)));

  const findGrammarTooltip = (word: WordItem): string | undefined => {
    const matched = grammarIssues.find(
      (issue) =>
        typeof issue.start_time === 'number' &&
        typeof issue.end_time === 'number' &&
        word.end >= issue.start_time - 0.05 &&
        word.start <= issue.end_time + 0.05
    );
    if (!matched) return undefined;
    return `Gợi ý sửa: "${matched.corrected}" — ${matched.explanation}`;
  };

  return (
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
        <h2 style={{ margin: 0, fontSize: '1.1rem' }}>
          Transcript tương tác (bấm vào từ để nghe lại)
        </h2>
        <div className="transcript-legend">
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ background: '#fef3c7', border: '1px solid #fcd34d' }}
            />
            Phát âm chưa rõ
          </span>
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ borderBottom: '2px wavy #dc2626', background: 'transparent' }}
            />
            Lỗi ngữ pháp
          </span>
        </div>
      </div>

      {words.length > 0 ? (
        <div className="transcript-flow">
          {words.map((word) => {
            const norm = normalizeToken(word.word);
            const isActive = currentTime >= word.start && currentTime <= word.end + 0.08;
            const isLowConf =
              lowConfTimestamps.has(`${norm}@${word.start.toFixed(2)}`) ||
              (lowConfWordSet.has(norm) && word.probability < 0.65);
            const grammarTooltip = findGrammarTooltip(word);

            const classes = ['word-btn'];
            if (isActive) classes.push('word-active');
            if (isLowConf) classes.push('word-low-conf');
            if (grammarTooltip) classes.push('word-grammar');

            const tooltipParts: string[] = [];
            if (isLowConf) {
              tooltipParts.push(`Độ rõ nhận diện: ${Math.round(word.probability * 100)}%`);
            }
            if (grammarTooltip) {
              tooltipParts.push(grammarTooltip);
            }

            return (
              <button
                key={`${word.index}-${word.start}`}
                type="button"
                className={classes.join(' ')}
                onClick={() => onSeek(word.start)}
                title={tooltipParts.join(' | ') || `Phát từ ${word.start.toFixed(1)}s`}
              >
                {word.word}
              </button>
            );
          })}
        </div>
      ) : (
        <p style={{ margin: 0, color: 'var(--text-muted)' }}>
          {transcriptText || 'Không có dữ liệu transcript.'}
        </p>
      )}
    </section>
  );
}
