import { useContext, useEffect, useState } from "react";
import { RoomEvent, type Participant, type Room } from "livekit-client";
import { decodeJsonPayload, isAgentParticipant } from "./livekitData";
import { VoiceSessionContext } from "./useVoiceSession";

export const TOPIC_STATUS = "s2e.status";

export interface AgentStatusState {
  orderingEnabled: boolean | null;
  agentState: string | null;
}

const INITIAL_STATUS: AgentStatusState = {
  orderingEnabled: null,
  agentState: null,
};

interface RawStatusPayload {
  ordering_enabled: boolean;
  agent_state: string;
}

function isValidStatusPayload(value: unknown): value is RawStatusPayload {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.ordering_enabled === "boolean" &&
    typeof record.agent_state === "string"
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
        orderingEnabled: parsed.ordering_enabled,
        agentState: parsed.agent_state,
      });
    };

    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [room]);

  return status;
}
