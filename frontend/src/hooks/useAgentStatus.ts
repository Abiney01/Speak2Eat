import { useContext, useEffect, useState } from "react";
import { RoomEvent, type Participant, type Room } from "livekit-client";
import { decodeJsonPayload, isAgentParticipant } from "./livekitData";
import { VoiceSessionContext } from "./useVoiceSession";

export const TOPIC_STATUS = "s2e.status";

export type OrderingMode = "disabled" | "simulated" | "live";

export interface AgentStatusState {
  orderingMode: OrderingMode | null;
  agentState: string | null;
  scenario: string | null;
}

const INITIAL_STATUS: AgentStatusState = {
  orderingMode: null,
  agentState: null,
  scenario: null,
};

interface RawStatusPayload {
  ordering_mode: OrderingMode;
  agent_state: string;
  scenario?: string;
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
    (record.scenario === undefined || typeof record.scenario === "string")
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
      });
    };

    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [room]);

  return status;
}
