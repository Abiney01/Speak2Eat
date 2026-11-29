export interface TranscriptEntry {
  id: string;
  speaker: "You" | "Speak2Eat";
  text: string;
  final: boolean;
}

interface TranscriptListProps {
  entries: TranscriptEntry[];
}

export function TranscriptList({ entries }: TranscriptListProps) {
  return (
    <section
      aria-label="Live transcript"
      aria-live="polite"
      className="flex flex-1 flex-col gap-3 border-t border-line pt-4"
    >
      <h2 className="text-sm font-medium text-ink-soft">Transcript</h2>
      {entries.length === 0 ? (
        <p className="text-base text-ink-soft">
          Tap Start to talk. What you say and what Speak2Eat replies will appear
          here.
        </p>
      ) : (
        <ul className="flex flex-col gap-3">
          {entries.map((entry) => (
            <li key={entry.id} className="max-w-[65ch] text-base leading-relaxed">
              <span className="font-semibold text-ink">{entry.speaker}: </span>
              <span className={entry.final ? "text-ink" : "text-ink-soft"}>
                {entry.text}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
