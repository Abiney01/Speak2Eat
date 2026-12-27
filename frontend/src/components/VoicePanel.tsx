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
  cartItemCount?: number;
}

function formatCheckoutCountdown(remainingMs: number): string {
  const totalSeconds = Math.max(0, Math.ceil(remainingMs / 1000));
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function VoicePanel({
  footer,
  onReviewOrder,
  cartItemCount = 0,
}: VoicePanelProps) {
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
    isWaitingForAgent = false,
    failedMessageId,
    chatError,
    sendMessage,
    retryMessage,
  } = useVoiceSession();
  const { agentState, message: agentMessage, checkoutOnlyExpiresAt } = useAgentStatus();

  const [sessionLimitNotice, setSessionLimitNotice] = useState<string | null>(null);
  const [confirmEndOpen, setConfirmEndOpen] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [showTranscript, setShowTranscript] = useState<boolean>(readTranscriptPref);
  const switchToChatBtnRef = useRef<HTMLButtonElement>(null);
  const continueWithChatBtnRef = useRef<HTMLButtonElement>(null);
  const prevModeRef = useRef(mode);
  const prevActiveRef = useRef(false);

  const isConnecting = state === "connecting";
  const isCheckoutOnly = agentState === "checkout_only";
  const isActive =
    state === "listening" || state === "thinking" || state === "speaking";

  useEffect(() => {
    if (!isCheckoutOnly || !checkoutOnlyExpiresAt) return;
    setNowMs(Date.now());
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [isCheckoutOnly, checkoutOnlyExpiresAt]);

  useEffect(() => {
    if (!isActive) setConfirmEndOpen(false);
  }, [isActive]);

  const handleRequestEnd = () => {
    if (cartItemCount > 0) {
      setConfirmEndOpen(true);
      return;
    }
    disconnect();
  };

  const remainingCheckoutMs =
    isCheckoutOnly && checkoutOnlyExpiresAt
      ? Math.max(0, checkoutOnlyExpiresAt - nowMs)
      : 0;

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

  const showConversationHeader = isActive && !isCheckoutOnly;
  const showLog = isActive && !isCheckoutOnly && (mode === "chat" || showTranscript);

  return (
    <section className="flex flex-col items-center gap-6 py-4">
      {isCheckoutOnly && (
        <div className="flex w-full max-w-md flex-col gap-4">
          <Banner variant="alert" title="Session limit reached">
            <div className="flex flex-col gap-3">
              <span>
                {agentMessage ||
                  "Voice and chat have ended, but your cart is still open for checkout."}
              </span>
              {checkoutOnlyExpiresAt && (
                <span className="text-sm font-medium tabular-nums">
                  Time left: {formatCheckoutCountdown(remainingCheckoutMs)}
                </span>
              )}
              <div className="flex flex-wrap items-center gap-2">
                {onReviewOrder && (
                  <Button
                    variant="go"
                    size="lg"
                    onClick={onReviewOrder}
                  >
                    Review order
                  </Button>
                )}
                <Button
                  variant="secondary"
                  size="md"
                  onClick={handleRequestEnd}
                >
                  End session
                </Button>
              </div>
            </div>
          </Banner>
        </div>
      )}

      {!isActive && !isCheckoutOnly && (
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

      {isActive && !isCheckoutOnly && mode === "voice" && (
        <>
          <PlateIndicator state={state} />

          <div className="flex w-full max-w-md flex-col items-center gap-5">
            <div className="flex flex-wrap items-center justify-center gap-3">
              <Button
                variant="secondary"
                size="md"
                onClick={handleRequestEnd}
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
                  onClick={handleRequestEnd}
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

      {confirmEndOpen && (
        <Banner variant="alert" title="End session?">
          <div className="flex flex-col gap-3">
            <span>Your cart will be lost if you end this session.</span>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setConfirmEndOpen(false)}
              >
                Keep session
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setConfirmEndOpen(false);
                  disconnect();
                }}
              >
                End and lose cart
              </Button>
            </div>
          </div>
        </Banner>
      )}

      {sessionLimitNotice && (
        <Banner variant="alert">{sessionLimitNotice}</Banner>
      )}

      {error && mode === "chat" && <Banner variant="alert">{error}</Banner>}

      {isActive && !isCheckoutOnly && mode === "chat" && (
        <ChatComposer
          isConnected={isActive}
          isConnecting={isConnecting || isWaitingForAgent}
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
