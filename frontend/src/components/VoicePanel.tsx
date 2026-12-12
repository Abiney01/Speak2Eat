import { useState, type ReactNode } from "react";
import { useVoiceSession } from "../hooks/useVoiceSession";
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
}

export function VoicePanel({ footer }: VoicePanelProps) {
  const { state, connect, disconnect, entries, error } = useVoiceSession();
  const [showTranscript, setShowTranscript] = useState<boolean>(readTranscriptPref);

  const isActive =
    state === "listening" || state === "thinking" || state === "speaking";
  const isConnecting = state === "connecting";

  const handleToggleTranscript = (checked: boolean) => {
    setShowTranscript(checked);
    writeTranscriptPref(checked);
  };

  return (
    <section className="flex flex-col items-center gap-6 py-4">
      <PlateIndicator state={state} />

      <div className="flex w-full max-w-md flex-col items-center gap-5">
        <div className="flex flex-wrap items-center justify-center gap-4">
          {!isActive ? (
            <Button
              variant="go"
              size="lg"
              onClick={() => void connect()}
              disabled={isConnecting}
              className="w-full sm:w-auto sm:min-w-56"
            >
              {isConnecting ? "Connecting" : "Start voice session"}
            </Button>
          ) : (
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
          )}

          <Switch
            checked={showTranscript}
            onCheckedChange={handleToggleTranscript}
            label="Show transcript"
          />
        </div>

        {footer}
      </div>

      {error && <Banner variant="alert">{error}</Banner>}

      {showTranscript && <TranscriptList entries={entries} />}
    </section>
  );
}
