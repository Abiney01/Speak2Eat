import { useEffect, useRef, useState, type ReactNode } from "react";
import { useVoiceSession } from "../hooks/useVoiceSession";
import { ChatComposer } from "./ChatComposer";
import { PlateIndicator } from "./PlateIndicator";
import { TranscriptList } from "./TranscriptList";
import { Banner, Button, Icon, Switch } from "./ui";

const TRANSCRIPT_STORAGE_KEY = "s2e.transcript";

function readTranscriptPref(): boolean {
  try {
    return window.localStorage.getItem(TRANSCRIPT_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

function writeTranscriptPref(value: boolean): void {
  try {
    window.localStorage.setItem(TRANSCRIPT_STORAGE_KEY, String(value));
  } catch {
    // Ignore storage access errors.
  }
}

interface VoicePanelProps {
  footer?: ReactNode;
  onReviewOrder?: () => void;
}

export function VoicePanel({ footer, onReviewOrder }: VoicePanelProps) {
  const {
    state,
    mode,
    connect,
    disconnect,
    switchMode,
    entries,
    error,
    isSending,
    isThinking,
    failedMessageId,
    chatError,
    sendMessage,
    retryMessage,
  } = useVoiceSession();

  const [showTranscript, setShowTranscript] = useState<boolean>(readTranscriptPref);
  const switchToChatBtnRef = useRef<HTMLButtonElement>(null);
  const continueWithChatBtnRef = useRef<HTMLButtonElement>(null);
  const prevModeRef = useRef(mode);
  const prevActiveRef = useRef(false);

  const isConnecting = state === "connecting";
  const isActive =
    state === "listening" || state === "thinking" || state === "speaking";

  useEffect(() => {
    const wasChat = prevModeRef.current === "chat" && prevActiveRef.current;
    const isNowChat = mode === "chat" && isActive;
    if (wasChat && !isNowChat) {
      if (isActive) {
        switchToChatBtnRef.current?.focus();
      } else {
        continueWithChatBtnRef.current?.focus();
      }
    }
    prevModeRef.current = mode;
    prevActiveRef.current = isActive;
  }, [mode, isActive]);

  const handleToggleTranscript = (checked: boolean) => {
    setShowTranscript(checked);
    writeTranscriptPref(checked);
  };

  const showConversationHeader = isActive;
  const showLog = isActive && (mode === "chat" || showTranscript);

  return (
    <section className="flex flex-col items-center gap-6 py-4">
      {!isActive && (
        <>
          <PlateIndicator state={state} />

          <div className="flex w-full max-w-md flex-col items-center gap-5">
            <div className="flex w-full flex-col items-stretch justify-center gap-3 sm:flex-row sm:flex-wrap sm:items-center">
              <Button
                variant="go"
                size="lg"
                onClick={() => void connect("voice")}
                disabled={isConnecting}
                className="w-full sm:w-auto sm:min-w-52"
              >
                {isConnecting && mode === "voice"
                  ? "Connecting"
                  : "Start voice session"}
              </Button>

              <Button
                ref={continueWithChatBtnRef}
                variant="secondary"
                size="lg"
                onClick={() => void connect("chat")}
                disabled={isConnecting}
                className="w-full sm:w-auto sm:min-w-52"
              >
                <Icon size="sm">
                  <svg viewBox="0 0 24 24" fill="none">
                    <path
                      d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7A2.5 2.5 0 0 1 17.5 16H9l-4 3.5V16.5A2.5 2.5 0 0 1 4 14V6.5Z"
                      stroke="currentColor"
                      strokeWidth="1.8"
                      strokeLinejoin="round"
                    />
                  </svg>
                </Icon>
                {isConnecting && mode === "chat"
                  ? "Connecting"
                  : "Continue with chat"}
              </Button>
            </div>

            {footer}
          </div>
        </>
      )}

      {isActive && mode === "voice" && (
        <>
          <PlateIndicator state={state} />

          <div className="flex w-full max-w-md flex-col items-center gap-5">
            <div className="flex flex-wrap items-center justify-center gap-3">
              <Button
                variant="secondary"
                size="md"
                onClick={disconnect}
              >
                <Icon size="sm" className="text-alert">
                  <svg viewBox="0 0 16 16" fill="currentColor">
                    <rect x="3" y="3" width="10" height="10" rx="2" />
                  </svg>
                </Icon>
                End session
              </Button>

              <Button
                ref={switchToChatBtnRef}
                variant="ghost"
                size="sm"
                onClick={() => void switchMode("chat")}
              >
                Switch to chat
              </Button>
            </div>

            {footer}
          </div>
        </>
      )}

      {error && mode !== "chat" && <Banner variant="alert">{error}</Banner>}

      {showConversationHeader && (
        <section
          aria-label="Conversation"
          className="flex w-full flex-col gap-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
            <h2 className="text-sm font-medium text-ink-soft">Conversation</h2>
            {mode === "voice" && (
              <Switch
                checked={showTranscript}
                onCheckedChange={handleToggleTranscript}
                label="Show transcript"
              />
            )}
            {mode === "chat" && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => void switchMode("voice")}
                >
                  Switch to voice
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={disconnect}
                >
                  End chat
                </Button>
              </div>
            )}
          </div>

          {showLog && (
            <TranscriptList
              entries={entries}
              mode={mode}
              isThinking={mode === "chat" ? isThinking : false}
              chatError={mode === "chat" ? chatError : null}
              failedMessageId={mode === "chat" ? failedMessageId : null}
              onRetry={(id) => void retryMessage(id)}
              onReviewOrder={onReviewOrder}
            />
          )}
        </section>
      )}

      {error && mode === "chat" && <Banner variant="alert">{error}</Banner>}

      {isActive && mode === "chat" && (
        <ChatComposer
          isConnected={isActive}
          isConnecting={isConnecting}
          isSending={isSending}
          isThinking={isThinking}
          showSuggestions={entries.length === 0}
          onSend={sendMessage}
          autoFocus
        />
      )}
    </section>
  );
}
