import { createContext, useContext } from "react";
import type { Room } from "livekit-client";
import type { VoiceState } from "../components/PlateIndicator";
import type { ConversationEntry } from "./conversationStore";
import type { SessionMode } from "./livekitData";
import { VoiceSessionProvider } from "./VoiceSessionProvider";

export interface VoiceSessionContextValue {
  state: VoiceState;
  mode: SessionMode;
  sessionId: string | null;
  connect: (initialMode?: SessionMode) => Promise<void>;
  disconnect: () => void;
  switchMode: (nextMode: SessionMode) => Promise<void>;
  entries: ConversationEntry[];
  error: string | null;
  room: Room | null;
  isSending: boolean;
  isThinking: boolean;
  isWaitingForAgent?: boolean;
  failedMessageId: string | null;
  chatError: string | null;
  sendMessage: (rawText: string) => Promise<boolean>;
  retryMessage: (messageId: string) => Promise<boolean>;
  cancelOrderRedirect: () => void;
  registerOrderRedirectHandler: (handler: (orderRef: string | null) => void) => () => void;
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
