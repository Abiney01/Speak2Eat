import { createContext, useContext } from "react";
import type { Room } from "livekit-client";
import type { VoiceState } from "../components/PlateIndicator";
import type { TranscriptEntry } from "../components/TranscriptList";
import { VoiceSessionProvider } from "./VoiceSessionProvider";

export interface VoiceSessionContextValue {
  state: VoiceState;
  connect: () => Promise<void>;
  disconnect: () => void;
  entries: TranscriptEntry[];
  error: string | null;
  room: Room | null;
}

export const VoiceSessionContext =
  createContext<VoiceSessionContextValue | null>(null);

export { VoiceSessionProvider };

export function useVoiceSession(): VoiceSessionContextValue {
  const ctx = useContext(VoiceSessionContext);
  if (!ctx) {
    throw new Error(
      "useVoiceSession must be used within a VoiceSessionProvider",
    );
  }
  return ctx;
}
