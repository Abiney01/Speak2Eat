import { Icon } from "./ui";

export type VoiceState =
  | "disconnected"
  | "connecting"
  | "listening"
  | "thinking"
  | "speaking"
  | "error";

interface PlateIndicatorProps {
  state: VoiceState;
}

const STATE_LABEL: Record<VoiceState, string> = {
  disconnected: "Tap to start",
  connecting: "Connecting",
  listening: "Listening",
  thinking: "Thinking",
  speaking: "Speaking",
  error: "Needs attention",
};

const EQUALISER_BARS = [
  "h-3",
  "h-6",
  "h-9",
  "h-5",
  "h-7",
];

function EqualiserBars() {
  return (
    <div
      aria-hidden="true"
      className="flex items-center gap-1.5"
    >
      {EQUALISER_BARS.map((heightClass, index) => (
        <span
          key={index}
          className={`w-1 rounded-pill bg-live/80 motion-safe:animate-pulse motion-reduce:animate-none ${heightClass}`}
        />
      ))}
    </div>
  );
}

export function PlateIndicator({ state }: PlateIndicatorProps) {
  const isListening = state === "listening";
  const isSpeaking = state === "speaking";
  const isError = state === "error";
  const isConnecting = state === "connecting";
  const isThinking = state === "thinking";

  const outerRingClass = isListening
    ? "border-live/25"
    : isSpeaking
      ? "border-go/25"
      : isError
        ? "border-alert/25"
        : "border-ink/15";

  const middleRingClass = isListening
    ? "border-live/45"
    : isSpeaking
      ? "border-go/45"
      : isError
        ? "border-alert/45"
        : "border-ink/25";

  const discClass = isListening
    ? "bg-live text-live-ink border-2 border-live shadow-glow"
    : isSpeaking
      ? "bg-go/15 text-ink border-2 border-go"
      : isError
        ? "bg-alert-soft text-alert border-2 border-alert"
        : "bg-surface text-ink border-2 border-ink/40 shadow-card";

  const labelClass = isError
    ? "text-alert"
    : "text-ink";

  return (
    <div className="flex flex-col items-center gap-4">
      <div className="flex items-center justify-center gap-4 sm:gap-6">
        {isListening && <EqualiserBars />}

        <div
          aria-hidden="true"
          className={`relative flex h-42 w-42 items-center justify-center rounded-pill border transition-colors duration-(--dur-base) ease-out motion-reduce:transition-none sm:h-56 sm:w-56 ${outerRingClass}`}
        >
          <div
            className={`flex h-34 w-34 items-center justify-center rounded-pill border transition-colors duration-(--dur-base) ease-out motion-reduce:transition-none sm:h-46 sm:w-46 ${middleRingClass}`}
          >
            <div
              className={`relative flex h-26 w-26 items-center justify-center rounded-pill transition-all duration-(--dur-base) ease-out motion-reduce:transition-none sm:h-34 sm:w-34 ${discClass}`}
            >
              {(isConnecting || isThinking) && (
                <span
                  className={`pointer-events-none absolute inset-0 rounded-pill border-2 ${
                    isConnecting
                      ? "border-dashed border-ink motion-safe:animate-spin"
                      : "border-ink/25 border-t-ink motion-safe:animate-spin"
                  }`}
                />
              )}
              <Icon size="lg" className="h-8 w-8 sm:h-10 sm:w-10">
                <svg viewBox="0 0 24 24" fill="none">
                  <rect
                    x="9"
                    y="3"
                    width="6"
                    height="11"
                    rx="3"
                    stroke="currentColor"
                    strokeWidth="1.8"
                  />
                  <path
                    d="M6 11a6 6 0 0 0 12 0M12 17v4M9 21h6"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                  />
                </svg>
              </Icon>
            </div>
          </div>
        </div>

        {isListening && <EqualiserBars />}
      </div>

      <div className="flex flex-col items-center gap-1 text-center">
        <p className={`text-2xl font-semibold tracking-tight sm:text-3xl ${labelClass}`}>
          {STATE_LABEL[state]}
        </p>
        {isListening && (
          <p className="text-sm text-ink-soft">
            Tell me what you would like to eat...
          </p>
        )}
      </div>
    </div>
  );
}
