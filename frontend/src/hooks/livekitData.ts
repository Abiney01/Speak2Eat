import { ParticipantKind, type Participant } from "livekit-client";

const decoder = new TextDecoder();

export function isAgentParticipant(
  participant: Participant | undefined,
  localIdentity?: string,
): boolean {
  if (!participant) return false;
  if (localIdentity && participant.identity === localIdentity) return false;
  return Boolean(participant.isAgent) || participant.kind === ParticipantKind.AGENT;
}

export function decodeJsonPayload(payload: Uint8Array): unknown {
  try {
    return JSON.parse(decoder.decode(payload));
  } catch {
    return null;
  }
}
