import { useEffect, useRef } from "react";

export interface TranscriptEntry {
  id: string;
  speaker: "You" | "Speak2Eat";
  text: string;
  final: boolean;
}

interface TranscriptListProps {
  entries: TranscriptEntry[];
}

const BOTTOM_THRESHOLD_PX = 24;

export function TranscriptList({ entries }: TranscriptListProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const isAtBottomRef = useRef(true);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    isAtBottomRef.current =
      el.scrollHeight - el.scrollTop - el.clientHeight <= BOTTOM_THRESHOLD_PX;
  };

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !isAtBottomRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [entries]);

  return (
    <section
      aria-label="Live transcript"
      className="flex w-full flex-col gap-3 border-t border-line pt-4"
    >
      <h2 className="text-sm font-medium text-ink-soft">Transcript</h2>
      <div
        ref={scrollRef}
        role="log"
        aria-live="polite"
        onScroll={handleScroll}
        className="max-h-72 overflow-y-auto pr-1"
      >
        {entries.length === 0 ? (
          <p className="text-base text-ink-soft">
            Tap Start to talk. What you say and what Speak2Eat replies will
            appear here.
          </p>
        ) : (
          <ul className="flex flex-col gap-3">
            {entries.map((entry) => (
              <li
                key={entry.id}
                className="max-w-[65ch] text-base leading-relaxed"
              >
                <span className="font-semibold text-ink">
                  {entry.speaker}:{" "}
                </span>
                <span className={entry.final ? "text-ink" : "text-ink-soft"}>
                  {entry.text}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
