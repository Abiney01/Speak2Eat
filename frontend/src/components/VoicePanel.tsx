import { useEffect, useRef, useState, type ReactNode } from "react";
import { useAgentStatus } from "../hooks/useAgentStatus";
import { useVoiceSession } from "../hooks/useVoiceSession";
import { ChatComposer } from "./ChatComposer";
import { PlateIndicator } from "./PlateIndicator";
import { TranscriptList } from "./TranscriptList";
import { Banner, Button, ChatBubbleIcon, Icon, StopSquareIcon, Switch } from "./ui";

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
  const { agentState, message: agentMessage } = useAgentStatus();

  const [sessionLimitNotice, setSessionLimitNotice] = useState<string | null>(null);
  const [showTranscript, setShowTranscript] = useState<boolean>(readTranscriptPref);
  const switchToChatBtnRef = useRef<HTMLButtonElement>(null);
  const continueWithChatBtnRef = useRef<HTMLButtonElement>(null);
  const prevModeRef = useRef(mode);
  const prevActiveRef = useRef(false);

  const isConnecting = state === "connecting";
  const isActive =
    state === "listening" || state === "thinking" || state === "speaking";

  useEffect(() => {
    if (agentState === "session_limit") {
      setSessionLimitNotice(
        agentMessage || "Session limit crossed. Try again with a new session.",
      );
    } else if (isConnecting) {
      setSessionLimitNotice(null);
    }
  }, [agentState, agentMessage, isConnecting]);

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
                  <ChatBubbleIcon />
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
                  <StopSquareIcon />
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

      {sessionLimitNotice && (
        <Banner variant="alert">{sessionLimitNotice}</Banner>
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
