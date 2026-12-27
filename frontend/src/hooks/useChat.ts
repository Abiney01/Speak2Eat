import { useCallback, useEffect, useRef, useState } from "react";
import { RoomEvent, type Participant, type Room } from "livekit-client";
import type {
  ConversationEntry,
  MessageDeliveryStatus,
} from "./conversationStore";
import {
  TOPIC_CHAT,
  TOPIC_CHAT_REPLY,
  decodeJsonPayload,
  encodeJsonPayload,
  isAgentParticipant,
  isValidChatReplyPayload,
  normalizeChatText,
  resolveAgentIdentity,
  type ChatOutgoingPayload,
} from "./livekitData";

function createMessageId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

const DEFAULT_AGENT_READY_TIMEOUT_MS = 10_000;

interface UseChatOptions {
  room: Room | null;
  sessionId: string | null;
  entries: ConversationEntry[];
  upsertEntry: (entry: ConversationEntry) => void;
  updateEntryStatus: (id: string, status: MessageDeliveryStatus) => void;
  agentReadyTimeoutMs?: number;
}

interface UseChatResult {
  isSending: boolean;
  isThinking: boolean;
  isWaitingForAgent: boolean;
  failedMessageId: string | null;
  error: string | null;
  sendMessage: (rawText: string) => Promise<boolean>;
  retryMessage: (messageId: string) => Promise<boolean>;
  clearError: () => void;
  resetChat: () => void;
}

export function useChat({
  room,
  sessionId,
  entries,
  upsertEntry,
  updateEntryStatus,
  agentReadyTimeoutMs = DEFAULT_AGENT_READY_TIMEOUT_MS,
}: UseChatOptions): UseChatResult {
  const [isSending, setIsSending] = useState(false);
  const [isThinking, setIsThinking] = useState(false);
  const [isWaitingForAgent, setIsWaitingForAgent] = useState(false);
  const [failedMessageId, setFailedMessageId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const isSendingRef = useRef(false);
  const inFlightMessageIdRef = useRef<string | null>(null);
  const agentIdentityRef = useRef<string | null>(null);
  const currentEpochMessageIdsRef = useRef<Set<string>>(new Set());
  const sentMessageIdsRef = useRef<Set<string>>(new Set());
  const finalizedReplyIdsRef = useRef<Set<string>>(new Set());
  const pendingMessageRef = useRef<{ messageId: string; text: string } | null>(null);
  const pendingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const entriesRef = useRef<ConversationEntry[]>(entries);

  const clearPending = useCallback(() => {
    if (pendingTimerRef.current !== null) {
      clearTimeout(pendingTimerRef.current);
      pendingTimerRef.current = null;
    }
    pendingMessageRef.current = null;
    setIsWaitingForAgent(false);
  }, []);

  const sendPayloadToAgent = useCallback(
    async (
      targetRoom: Room,
      targetSessionId: string,
      agentIdentity: string,
      messageId: string,
      text: string,
    ): Promise<boolean> => {
      if (sentMessageIdsRef.current.has(messageId)) {
        return false;
      }
      sentMessageIdsRef.current.add(messageId);
      currentEpochMessageIdsRef.current.add(messageId);

      const payload: ChatOutgoingPayload = {
        type: "chat",
        session_id: targetSessionId,
        message_id: messageId,
        text,
      };

      isSendingRef.current = true;
      setIsSending(true);
      setIsWaitingForAgent(false);
      setError(null);

      try {
        await targetRoom.localParticipant.publishData(encodeJsonPayload(payload), {
          reliable: true,
          destinationIdentities: [agentIdentity],
          topic: TOPIC_CHAT,
        });
        updateEntryStatus(messageId, "sent");
        setFailedMessageId((prev) => (prev === messageId ? null : prev));
        inFlightMessageIdRef.current = messageId;
        setIsThinking(true);
        return true;
      } catch {
        sentMessageIdsRef.current.delete(messageId);
        updateEntryStatus(messageId, "failed");
        setFailedMessageId(messageId);
        setError("Message could not be sent. Try again.");
        return false;
      } finally {
        isSendingRef.current = false;
        setIsSending(false);
      }
    },
    [updateEntryStatus],
  );

  useEffect(() => {
    entriesRef.current = entries;
  }, [entries]);

  useEffect(() => {
    clearPending();
    agentIdentityRef.current = null;
    inFlightMessageIdRef.current = null;
    isSendingRef.current = false;
    currentEpochMessageIdsRef.current.clear();
    sentMessageIdsRef.current.clear();
    finalizedReplyIdsRef.current.clear();
    setIsSending(false);
    setIsThinking(false);
    setFailedMessageId(null);
    setError(null);

    if (!room) return;

    const flushPendingIfAgentReady = (identity: string) => {
      const pending = pendingMessageRef.current;
      if (!pending || !sessionId) return;
      clearPending();
      void sendPayloadToAgent(room, sessionId, identity, pending.messageId, pending.text);
    };

    const handleParticipantConnected = (participant: Participant) => {
      if (!isAgentParticipant(participant, room.localParticipant?.identity)) {
        return;
      }
      if (!participant.identity) return;
      agentIdentityRef.current = participant.identity;
      flushPendingIfAgentReady(participant.identity);
    };

    const handleData = (
      payload: Uint8Array,
      participant?: Participant,
      _kind?: unknown,
      topic?: string,
    ) => {
      if (topic !== TOPIC_CHAT_REPLY) return;
      if (!isAgentParticipant(participant, room.localParticipant?.identity)) {
        return;
      }
      if (participant?.identity) {
        agentIdentityRef.current = participant.identity;
        flushPendingIfAgentReady(participant.identity);
      }

      const parsed = decodeJsonPayload(payload);
      if (!isValidChatReplyPayload(parsed)) return;
      if (sessionId && parsed.session_id !== sessionId) return;
      if (!currentEpochMessageIdsRef.current.has(parsed.in_reply_to)) {
        return;
      }
      if (finalizedReplyIdsRef.current.has(parsed.message_id)) return;

      if (parsed.final) {
        finalizedReplyIdsRef.current.add(parsed.message_id);
      }

      upsertEntry({
        id: parsed.message_id,
        speaker: "Speak2Eat",
        text: parsed.text,
        final: parsed.final,
        source: "chat",
        inReplyTo: parsed.in_reply_to,
      });

      if (parsed.final) {
        if (
          inFlightMessageIdRef.current === null ||
          inFlightMessageIdRef.current === parsed.in_reply_to
        ) {
          inFlightMessageIdRef.current = null;
          setIsThinking(false);
        }
      }
    };

    room.on(RoomEvent.ParticipantConnected, handleParticipantConnected);
    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      clearPending();
      room.off(RoomEvent.ParticipantConnected, handleParticipantConnected);
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [room, sessionId, upsertEntry, clearPending, sendPayloadToAgent]);

  const publishChatPayload = useCallback(
    async (messageId: string, text: string): Promise<boolean> => {
      if (!room || !sessionId) {
        updateEntryStatus(messageId, "failed");
        setFailedMessageId(messageId);
        setError("Could not send message. Check your connection and try again.");
        return false;
      }
      if (sentMessageIdsRef.current.has(messageId)) {
        return false;
      }

      const agentIdentity = resolveAgentIdentity(room, agentIdentityRef.current);
      if (!agentIdentity) {
        pendingMessageRef.current = { messageId, text };
        isSendingRef.current = true;
        setIsSending(true);
        setIsWaitingForAgent(true);
        setError(null);
        pendingTimerRef.current = setTimeout(() => {
          const stillPending = pendingMessageRef.current;
          if (!stillPending || stillPending.messageId !== messageId) return;
          clearPending();
          isSendingRef.current = false;
          setIsSending(false);
          updateEntryStatus(messageId, "failed");
          setFailedMessageId(messageId);
          setError("Could not send message. Check your connection and try again.");
        }, agentReadyTimeoutMs);
        return true;
      }

      return sendPayloadToAgent(room, sessionId, agentIdentity, messageId, text);
    },
    [room, sessionId, updateEntryStatus, clearPending, sendPayloadToAgent, agentReadyTimeoutMs],
  );

  const sendMessage = useCallback(
    async (rawText: string): Promise<boolean> => {
      if (isSendingRef.current || inFlightMessageIdRef.current !== null) {
        return false;
      }
      const cleaned = normalizeChatText(rawText);
      if (!cleaned) {
        return false;
      }

      const messageId = createMessageId();
      upsertEntry({
        id: messageId,
        speaker: "You",
        text: cleaned,
        final: true,
        source: "chat",
        status: "sending",
      });

      return publishChatPayload(messageId, cleaned);
    },
    [publishChatPayload, upsertEntry],
  );

  const retryMessage = useCallback(
    async (messageId: string): Promise<boolean> => {
      if (isSendingRef.current || inFlightMessageIdRef.current !== null) {
        return false;
      }
      const target = entriesRef.current.find(
        (item) => item.id === messageId && item.speaker === "You",
      );
      if (!target) {
        return false;
      }
      const cleaned = normalizeChatText(target.text);
      if (!cleaned) {
        return false;
      }
      updateEntryStatus(messageId, "sending");
      return publishChatPayload(messageId, cleaned);
    },
    [publishChatPayload, updateEntryStatus],
  );

  const clearError = useCallback(() => {
    setError(null);
    setFailedMessageId(null);
  }, []);

  const resetChat = useCallback(() => {
    clearPending();
    currentEpochMessageIdsRef.current.clear();
    sentMessageIdsRef.current.clear();
    inFlightMessageIdRef.current = null;
    isSendingRef.current = false;
    finalizedReplyIdsRef.current.clear();
    setIsSending(false);
    setIsThinking(false);
    setFailedMessageId(null);
    setError(null);
  }, [clearPending]);

  return {
    isSending,
    isThinking,
    isWaitingForAgent,
    failedMessageId,
    error,
    sendMessage,
    retryMessage,
    clearError,
    resetChat,
  };
}
