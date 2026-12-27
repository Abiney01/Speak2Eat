import { useContext, useEffect, useState } from "react";
import { RoomEvent, type Participant, type Room } from "livekit-client";
import { decodeJsonPayload, isAgentParticipant } from "./livekitData";
import { VoiceSessionContext } from "./useVoiceSession";

export const TOPIC_STATUS = "s2e.status";

type OrderingMode = "disabled" | "simulated" | "live";

interface AgentStatusState {
  orderingMode: OrderingMode | null;
  agentState: string | null;
  scenario: string | null;
  message?: string | null;
  checkoutOnlyExpiresAt?: number | null;
}

const INITIAL_STATUS: AgentStatusState = {
  orderingMode: null,
  agentState: null,
  scenario: null,
  message: null,
  checkoutOnlyExpiresAt: null,
};

interface RawStatusPayload {
  ordering_mode: OrderingMode;
  agent_state: string;
  scenario?: string;
  message?: string;
  checkout_only_expires_at?: number;
}

function isValidStatusPayload(value: unknown): value is RawStatusPayload {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  const modeValid =
    record.ordering_mode === "disabled" ||
    record.ordering_mode === "simulated" ||
    record.ordering_mode === "live";
  return (
    modeValid &&
    typeof record.agent_state === "string" &&
    (record.scenario === undefined || typeof record.scenario === "string") &&
    (record.message === undefined || typeof record.message === "string") &&
    (record.checkout_only_expires_at === undefined ||
      (typeof record.checkout_only_expires_at === "number" &&
        Number.isFinite(record.checkout_only_expires_at)))
  );
}

export function useAgentStatus(roomOverride?: Room | null): AgentStatusState {
  const sessionCtx = useContext(VoiceSessionContext);
  const room = roomOverride !== undefined ? roomOverride : (sessionCtx?.room ?? null);

  const [status, setStatus] = useState<AgentStatusState>(INITIAL_STATUS);

  useEffect(() => {
    setStatus(INITIAL_STATUS);
    if (!room) return;

    const handleData = (
      payload: Uint8Array,
      participant?: Participant,
      _kind?: unknown,
      topic?: string,
    ) => {
      if (topic !== TOPIC_STATUS) return;
      if (!isAgentParticipant(participant, room.localParticipant?.identity)) {
        return;
      }
      const parsed = decodeJsonPayload(payload);
      if (!isValidStatusPayload(parsed)) return;

      setStatus({
        orderingMode: parsed.ordering_mode,
        agentState: parsed.agent_state,
        scenario: typeof parsed.scenario === "string" ? parsed.scenario : null,
        message: typeof parsed.message === "string" ? parsed.message : null,
        checkoutOnlyExpiresAt:
          typeof parsed.checkout_only_expires_at === "number"
            ? parsed.checkout_only_expires_at
            : null,
      });
    };

    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [room]);

  return status;
}
