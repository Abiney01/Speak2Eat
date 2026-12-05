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

export function PlateIndicator({ state }: PlateIndicatorProps) {
  const rimClass =
    state === "disconnected"
      ? "border-ink/40"
      : state === "connecting"
        ? "border-dashed border-ink motion-safe:animate-spin"
        : state === "thinking"
          ? "border-ink/25 border-t-ink motion-safe:animate-spin"
          : state === "error"
            ? "border-alert"
            : "border-ink";

  const innerClass =
    state === "listening"
      ? "bg-live opacity-80 motion-safe:scale-100"
      : state === "speaking"
        ? "bg-go opacity-25 motion-safe:scale-105"
        : "bg-transparent opacity-0";

  return (
    <div className="flex flex-col items-center gap-3">
      <div
        className={`relative flex h-42 w-42 items-center justify-center rounded-full border-2 transition-transform duration-200 ease-out sm:h-56 sm:w-56 ${rimClass}`}
        aria-hidden="true"
      >
        <div
          className={`h-24 w-24 rounded-full transition-all duration-200 ease-out sm:h-32 sm:w-32 ${innerClass}`}
        />
      </div>
      <p className="text-sm font-medium text-ink">{STATE_LABEL[state]}</p>
    </div>
  );
}
