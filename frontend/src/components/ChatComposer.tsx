import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { CHAT_SUGGESTIONS } from "../constants/chatSuggestions";
import { MAX_CHAT_TEXT_LENGTH } from "../hooks/livekitData";
import { Chip, Icon, IconButton } from "./ui";

interface ChatComposerProps {
  isConnected: boolean;
  isConnecting: boolean;
  isSending: boolean;
  isThinking: boolean;
  showSuggestions: boolean;
  onSend: (text: string) => Promise<boolean>;
  autoFocus?: boolean;
}

const COUNTER_THRESHOLD = MAX_CHAT_TEXT_LENGTH - 50;

export function ChatComposer({
  isConnected,
  isConnecting,
  isSending,
  isThinking,
  showSuggestions,
  onSend,
  autoFocus = false,
}: ChatComposerProps) {
  const inputId = useId();
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (autoFocus) {
      textareaRef.current?.focus();
    }
  }, [autoFocus]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    const lineHeight = 24;
    const maxHeight = lineHeight * 4 + 20;
    el.style.height = `${Math.min(el.scrollHeight, maxHeight)}px`;
  }, [text]);

  const isInputDisabled = !isConnected;
  const isBusy = isConnecting || isSending || isThinking;
  const isDisabled = isInputDisabled || isBusy;
  const disabledReason = isConnecting
    ? "Connecting to Speak2Eat..."
    : !isConnected
      ? "Not connected."
      : isSending
        ? "Sending message..."
        : null;

  const canSubmit = !isDisabled && text.trim().length > 0 && text.trim().length <= MAX_CHAT_TEXT_LENGTH;
  const showCounter = text.length >= COUNTER_THRESHOLD;

  const submitText = async (raw: string) => {
    if (isDisabled) return;
    const trimmed = raw.trim();
    if (!trimmed || trimmed.length > MAX_CHAT_TEXT_LENGTH) return;
    const ok = await onSend(trimmed);
    if (ok) {
      setText("");
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void submitText(text);
    }
  };

  return (
    <div className="flex w-full flex-col gap-3">
      {showSuggestions && (
        <div className="flex flex-wrap gap-2" aria-label="Suggestions">
          {CHAT_SUGGESTIONS.map((suggestion) => (
            <Chip
              key={suggestion}
              disabled={isDisabled}
              onSelect={() => {
                setText(suggestion);
                void submitText(suggestion);
              }}
            >
              {suggestion}
            </Chip>
          ))}
        </div>
      )}

      {disabledReason && (
        <p className="text-sm text-ink-soft" aria-live="polite">
          {disabledReason}
        </p>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submitText(text);
        }}
        className="flex w-full items-end gap-2"
      >
        <div className="flex flex-1 flex-col gap-1">
          <label htmlFor={inputId} className="sr-only">
            Message
          </label>
          <textarea
            ref={textareaRef}
            id={inputId}
            rows={1}
            maxLength={MAX_CHAT_TEXT_LENGTH}
            value={text}
            disabled={isInputDisabled}
            aria-busy={isBusy || undefined}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type what you'd like to order"
            className="w-full min-h-12 resize-none rounded-field border border-line-strong bg-surface px-3.5 py-2.5 text-base text-ink placeholder:text-ink-soft transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:cursor-not-allowed disabled:opacity-50"
          />
          {showCounter && (
            <p className="text-right text-xs tabular-nums text-ink-soft">
              {text.length}/{MAX_CHAT_TEXT_LENGTH}
            </p>
          )}
        </div>

        <IconButton
          type="submit"
          variant="go"
          size="lg"
          aria-label="Send message"
          disabled={!canSubmit}
          loading={isSending}
        >
          <Icon size="md">
            <svg viewBox="0 0 24 24" fill="none">
              <path
                d="M4 12h15M13 5l7 7-7 7"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </Icon>
        </IconButton>
      </form>
    </div>
  );
}
