import { useEffect, useRef } from "react";
import type { ConversationEntry } from "../hooks/conversationStore";
import type { SessionMode } from "../hooks/livekitData";
import { Banner, Button } from "./ui";

export type TranscriptEntry = ConversationEntry;

interface TranscriptListProps {
  entries: ConversationEntry[];
  mode?: SessionMode;
  isThinking?: boolean;
  chatError?: string | null;
  failedMessageId?: string | null;
  onRetry?: (messageId: string) => void;
  onReviewOrder?: () => void;
}

const BOTTOM_THRESHOLD_PX = 24;

export function TranscriptList({
  entries,
  mode = "voice",
  isThinking = false,
  chatError = null,
  failedMessageId = null,
  onRetry,
  onReviewOrder,
}: TranscriptListProps) {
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
  }, [entries, isThinking, chatError]);

  const scrollHeightClass =
    mode === "chat"
      ? "max-h-[60vh] min-h-[240px]"
      : "max-h-72";

  const lastEntry = entries[entries.length - 1];
  const hasStreamingReply =
    lastEntry?.speaker === "Speak2Eat" && lastEntry.final === false;
  const showTypingIndicator = isThinking && !hasStreamingReply;

  return (
    <div
      ref={scrollRef}
      role="log"
      aria-live="polite"
      onScroll={handleScroll}
      className={`s2e-log-scroll w-full overflow-y-auto pr-1 ${scrollHeightClass}`}
    >
      {entries.length === 0 && !showTypingIndicator ? (
        <p className="text-base text-ink-soft">
          {mode === "chat"
            ? "Type what you'd like to order or tap a suggestion below."
            : "Tap Start to talk. What you say and what Speak2Eat replies will appear here."}
        </p>
      ) : (
        <ul className="flex flex-col gap-3">
          {entries.map((entry) => (
            <li
              key={entry.id}
              className="flex max-w-[65ch] flex-col gap-2 text-base leading-relaxed"
            >
              <div>
                <span className="font-semibold text-ink">
                  {entry.speaker}:{" "}
                </span>
                <span className={entry.final ? "text-ink" : "text-ink-soft"}>
                  {entry.text}
                </span>
              </div>

              {entry.checkoutReady && onReviewOrder && (
                <div className="md:hidden">
                  <Button
                    variant="primary"
                    size="md"
                    className="md:hidden"
                    onClick={onReviewOrder}
                  >
                    Review order
                  </Button>
                </div>
              )}
            </li>
          ))}
          {showTypingIndicator && (
            <li className="flex max-w-[65ch] items-center gap-2 text-base leading-relaxed">
              <span className="font-semibold text-ink">Speak2Eat:</span>
              <span aria-hidden="true" className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-ink-soft opacity-100 motion-safe:animate-[typing-dot_1s_ease-in-out_0ms_infinite] motion-reduce:animate-none" />
                <span className="h-2 w-2 rounded-full bg-ink-soft opacity-60 motion-safe:animate-[typing-dot_1s_ease-in-out_150ms_infinite] motion-reduce:animate-none" />
                <span className="h-2 w-2 rounded-full bg-ink-soft opacity-35 motion-safe:animate-[typing-dot_1s_ease-in-out_300ms_infinite] motion-reduce:animate-none" />
              </span>
              <span className="sr-only">Speak2Eat is typing</span>
            </li>
          )}
        </ul>
      )}

      {chatError && (
        <div className="mt-3">
          <Banner
            variant="alert"
            action={
              failedMessageId && onRetry ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => onRetry(failedMessageId)}
                >
                  Retry
                </Button>
              ) : undefined
            }
          >
            {chatError}
          </Banner>
        </div>
      )}
    </div>
  );
}
