import { ParticipantKind, type Participant, type Room } from "livekit-client";

export const TOPIC_CHAT = "s2e.chat";
export const TOPIC_CHAT_REPLY = "s2e.chat_reply";
export const TOPIC_MODE = "s2e.mode";

export const MAX_CHAT_TEXT_LENGTH = 500;

export type SessionMode = "voice" | "chat";

export interface ChatOutgoingPayload {
  type: "chat";
  session_id: string;
  message_id: string;
  text: string;
}

export interface ChatReplyPayload {
  session_id: string;
  in_reply_to: string;
  message_id: string;
  text: string;
  final: boolean;
}

export interface ModeOutgoingPayload {
  type: "mode";
  session_id: string;
  mode: SessionMode;
}

const decoder = new TextDecoder();
const encoder = new TextEncoder();

export function isAgentParticipant(
  participant: Participant | undefined,
  localIdentity?: string,
): boolean {
  if (!participant) return false;
  if (localIdentity && participant.identity === localIdentity) return false;
  return Boolean(participant.isAgent) || participant.kind === ParticipantKind.AGENT;
}

export function resolveAgentIdentity(
  room: Room | null,
  fallbackIdentity: string | null = null,
): string | null {
  if (fallbackIdentity) return fallbackIdentity;
  if (!room?.remoteParticipants) return null;
  for (const participant of room.remoteParticipants.values()) {
    if (isAgentParticipant(participant, room.localParticipant?.identity)) {
      return participant.identity;
    }
  }
  return null;
}

export function decodeJsonPayload(payload: Uint8Array): unknown {
  try {
    return JSON.parse(decoder.decode(payload));
  } catch {
    return null;
  }
}

export function encodeJsonPayload(payload: unknown): Uint8Array<ArrayBuffer> {
  return encoder.encode(JSON.stringify(payload)) as Uint8Array<ArrayBuffer>;
}

export function stripControlChars(text: string): string {
  let out = "";
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code === 0x0a || code === 0x0d || code === 0x09) {
      out += " ";
    } else if (code < 0x20 || code === 0x7f) {
      continue;
    } else {
      out += text[i];
    }
  }
  return out;
}

export function normalizeChatText(raw: string): string | null {
  const cleaned = stripControlChars(raw).trim();
  if (cleaned.length < 1 || cleaned.length > MAX_CHAT_TEXT_LENGTH) {
    return null;
  }
  return cleaned;
}

export function isValidChatOutgoingPayload(
  value: unknown,
): value is ChatOutgoingPayload {
  if (typeof value !== "object" || value === null) return false;
  const r = value as Record<string, unknown>;
  if (r.type !== "chat") return false;
  if (typeof r.session_id !== "string" || r.session_id.length === 0) return false;
  if (typeof r.message_id !== "string" || r.message_id.length === 0) return false;
  if (typeof r.text !== "string") return false;
  const trimmed = r.text.trim();
  return trimmed.length >= 1 && trimmed.length <= MAX_CHAT_TEXT_LENGTH;
}

export function isValidChatReplyPayload(
  value: unknown,
): value is ChatReplyPayload {
  if (typeof value !== "object" || value === null) return false;
  const r = value as Record<string, unknown>;
  return (
    typeof r.session_id === "string" &&
    r.session_id.length > 0 &&
    typeof r.in_reply_to === "string" &&
    r.in_reply_to.length > 0 &&
    typeof r.message_id === "string" &&
    r.message_id.length > 0 &&
    typeof r.text === "string" &&
    typeof r.final === "boolean"
  );
}

export function isValidModeOutgoingPayload(
  value: unknown,
): value is ModeOutgoingPayload {
  if (typeof value !== "object" || value === null) return false;
  const r = value as Record<string, unknown>;
  return (
    r.type === "mode" &&
    typeof r.session_id === "string" &&
    r.session_id.length > 0 &&
    (r.mode === "voice" || r.mode === "chat")
  );
}
