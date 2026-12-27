import { act, renderHook } from "@testing-library/react";
import { ParticipantKind, RoomEvent, type Room } from "livekit-client";
import { describe, expect, it, vi } from "vitest";
import { useConversationStore } from "./conversationStore";
import {
  MAX_CHAT_TEXT_LENGTH,
  TOPIC_CHAT,
  TOPIC_CHAT_REPLY,
  isValidChatOutgoingPayload,
  isValidChatReplyPayload,
  isValidModeOutgoingPayload,
  normalizeChatText,
} from "./livekitData";
import { useChat } from "./useChat";

type DataListener = (...args: unknown[]) => void;

class FakeRoom {
  localParticipant = {
    identity: "user-1",
    publishData: vi.fn().mockResolvedValue(undefined),
  };
  remoteParticipants = new Map<string, unknown>([
    [
      "speak2eat-agent",
      {
        identity: "speak2eat-agent",
        isAgent: true,
        kind: ParticipantKind.AGENT,
      },
    ],
  ]);
  private listeners = new Set<DataListener>();
  private participantListeners = new Set<DataListener>();

  on(event: RoomEvent, cb: DataListener) {
    if (event === RoomEvent.DataReceived) {
      this.listeners.add(cb);
    } else if (event === RoomEvent.ParticipantConnected) {
      this.participantListeners.add(cb);
    }
  }

  off(event: RoomEvent, cb: DataListener) {
    if (event === RoomEvent.DataReceived) {
      this.listeners.delete(cb);
    } else if (event === RoomEvent.ParticipantConnected) {
      this.participantListeners.delete(cb);
    }
  }

  connectAgent(
    participant: {
      identity: string;
      isAgent?: boolean;
      kind?: ParticipantKind;
    } = {
      identity: "speak2eat-agent",
      isAgent: true,
      kind: ParticipantKind.AGENT,
    },
  ) {
    this.remoteParticipants.set(participant.identity, participant);
    for (const cb of this.participantListeners) {
      cb(participant);
    }
  }

  emitData(
    topic: string,
    payload: unknown,
    participant: {
      identity: string;
      isAgent?: boolean;
      kind?: ParticipantKind;
    } = {
      identity: "speak2eat-agent",
      isAgent: true,
      kind: ParticipantKind.AGENT,
    },
  ) {
    const encoded = new TextEncoder().encode(JSON.stringify(payload));
    for (const cb of this.listeners) {
      cb(encoded, participant, undefined, topic);
    }
  }
}

function useChatHarness(
  room: Room | null,
  sessionId: string | null,
  agentReadyTimeoutMs?: number,
) {
  const store = useConversationStore();
  const chat = useChat({
    room,
    sessionId,
    entries: store.entries,
    upsertEntry: store.upsertEntry,
    updateEntryStatus: store.updateEntryStatus,
    agentReadyTimeoutMs,
  });
  return { ...store, ...chat };
}

describe("livekitData chat & mode validators", () => {
  it("validates s2e.chat, s2e.chat_reply, and s2e.mode payloads", () => {
    expect(
      isValidChatOutgoingPayload({
        type: "chat",
        session_id: "sess-1",
        message_id: "msg-1",
        text: "One masala dosa",
      }),
    ).toBe(true);

    expect(
      isValidChatOutgoingPayload({
        type: "chat",
        session_id: "sess-1",
        message_id: "msg-1",
        text: "   ",
      }),
    ).toBe(false);

    expect(
      isValidChatOutgoingPayload({
        type: "chat",
        session_id: "sess-1",
        message_id: "msg-1",
        text: "a".repeat(MAX_CHAT_TEXT_LENGTH + 1),
      }),
    ).toBe(false);

    expect(
      isValidChatReplyPayload({
        session_id: "sess-1",
        in_reply_to: "msg-1",
        message_id: "rep-1",
        text: "Added Masala Dosa.",
        final: true,
      }),
    ).toBe(true);

    expect(
      isValidChatReplyPayload({
        session_id: "sess-1",
        in_reply_to: "msg-1",
        message_id: "rep-1",
        text: "Added Masala Dosa.",
      }),
    ).toBe(false);

    expect(
      isValidModeOutgoingPayload({
        type: "mode",
        session_id: "sess-1",
        mode: "chat",
      }),
    ).toBe(true);

    expect(
      isValidModeOutgoingPayload({
        type: "mode",
        session_id: "sess-1",
        mode: "invalid",
      }),
    ).toBe(false);
  });

  it("strips control characters and enforces 1..500 length in normalizeChatText", () => {
    expect(normalizeChatText("  hello\x00\nworld  ")).toBe("hello world");
    expect(normalizeChatText("   \x07  ")).toBeNull();
    expect(normalizeChatText("x".repeat(MAX_CHAT_TEXT_LENGTH))).toHaveLength(
      MAX_CHAT_TEXT_LENGTH,
    );
    expect(normalizeChatText("x".repeat(MAX_CHAT_TEXT_LENGTH + 1))).toBeNull();
  });
});

describe("useChat", () => {
  it("sends chat message, maintains ordering across streaming chunks, and enforces one in-flight turn", async () => {
    const room = new FakeRoom();
    const { result } = renderHook(() =>
      useChatHarness(room as unknown as Room, "sess-1"),
    );

    let sent = false;
    await act(async () => {
      sent = await result.current.sendMessage("One masala dosa");
    });

    expect(sent).toBe(true);
    expect(result.current.isThinking).toBe(true);
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0]).toMatchObject({
      speaker: "You",
      text: "One masala dosa",
      final: true,
      status: "sent",
    });

    const call = room.localParticipant.publishData.mock.calls[0];
    expect(call?.[1]).toEqual({
      reliable: true,
      destinationIdentities: ["speak2eat-agent"],
      topic: TOPIC_CHAT,
    });
    const sentPayload = JSON.parse(
      new TextDecoder().decode(call?.[0] as Uint8Array),
    );
    expect(sentPayload.session_id).toBe("sess-1");
    expect(sentPayload.text).toBe("One masala dosa");

    // Second send while first is in-flight is blocked
    let secondSent = true;
    await act(async () => {
      secondSent = await result.current.sendMessage("And filter coffee");
    });
    expect(secondSent).toBe(false);
    expect(room.localParticipant.publishData).toHaveBeenCalledTimes(1);

    // Streaming chunk (final: false)
    act(() => {
      room.emitData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: sentPayload.message_id,
        message_id: "reply-1",
        text: "Adding Masala",
        final: false,
      });
    });
    expect(result.current.entries).toHaveLength(2);
    expect(result.current.entries[1]).toMatchObject({
      id: "reply-1",
      speaker: "Speak2Eat",
      text: "Adding Masala",
      final: false,
    });
    expect(result.current.isThinking).toBe(true);

    // Final chunk (final: true) updates in place and clears in-flight
    act(() => {
      room.emitData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: sentPayload.message_id,
        message_id: "reply-1",
        text: "Adding Masala Dosa to your cart.",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(2);
    expect(result.current.entries[1]).toMatchObject({
      id: "reply-1",
      speaker: "Speak2Eat",
      text: "Adding Masala Dosa to your cart.",
      final: true,
    });
    expect(result.current.isThinking).toBe(false);
  });

  it("supports retry after failed send without duplicating the user entry", async () => {
    const room = new FakeRoom();
    room.localParticipant.publishData.mockRejectedValueOnce(
      new Error("network down"),
    );

    const { result } = renderHook(() =>
      useChatHarness(room as unknown as Room, "sess-1"),
    );

    await act(async () => {
      const ok = await result.current.sendMessage("Two idlis");
      expect(ok).toBe(false);
    });

    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0].status).toBe("failed");
    expect(result.current.failedMessageId).toBe(result.current.entries[0].id);
    expect(result.current.error).toBeTruthy();
    expect(result.current.isThinking).toBe(false);

    const failedId = result.current.failedMessageId!;
    await act(async () => {
      const retried = await result.current.retryMessage(failedId);
      expect(retried).toBe(true);
    });

    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0]).toMatchObject({
      id: failedId,
      text: "Two idlis",
      status: "sent",
    });
    expect(result.current.failedMessageId).toBeNull();
    expect(result.current.error).toBeNull();
    expect(result.current.isThinking).toBe(true);
  });

  it("deduplicates finalized replies and ignores non-agent or wrong-session replies", async () => {
    const room = new FakeRoom();
    const { result } = renderHook(() =>
      useChatHarness(room as unknown as Room, "sess-1"),
    );

    await act(async () => {
      await result.current.sendMessage("One masala dosa");
    });
    const sentCall = room.localParticipant.publishData.mock.calls[0];
    const sentMsgId = JSON.parse(
      new TextDecoder().decode(sentCall?.[0] as Uint8Array),
    ).message_id as string;

    // Non-agent participant ignored
    act(() => {
      room.emitData(
        TOPIC_CHAT_REPLY,
        {
          session_id: "sess-1",
          in_reply_to: sentMsgId,
          message_id: "r-evil",
          text: "Fake reply",
          final: true,
        },
        {
          identity: "other-user",
          isAgent: false,
          kind: ParticipantKind.STANDARD,
        },
      );
    });
    expect(result.current.entries).toHaveLength(1);

    // Wrong session_id ignored
    act(() => {
      room.emitData(TOPIC_CHAT_REPLY, {
        session_id: "sess-other",
        in_reply_to: sentMsgId,
        message_id: "r-wrong-sess",
        text: "Wrong session",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(1);

    // Unsolicited reply (not matching a sent message in current epoch) ignored
    act(() => {
      room.emitData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: "unsolicited-id",
        message_id: "r-unsolicited",
        text: "Unsolicited reply",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(1);

    // Valid final reply accepted once, duplicate dropped
    act(() => {
      room.emitData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: sentMsgId,
        message_id: "r-1",
        text: "First reply",
        final: true,
      });
      room.emitData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: sentMsgId,
        message_id: "r-1",
        text: "Mutated duplicate",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(2);
    expect(result.current.entries[1].text).toBe("First reply");
  });

  it("queues first message before agent joins and sends exactly once when agent joins", async () => {
    const room = new FakeRoom();
    room.remoteParticipants.clear();

    const { result } = renderHook(() =>
      useChatHarness(room as unknown as Room, "sess-1", 5_000),
    );

    let ok = false;
    await act(async () => {
      ok = await result.current.sendMessage("Show menu");
    });

    expect(ok).toBe(true);
    expect(result.current.isWaitingForAgent).toBe(true);
    expect(result.current.error).toBeNull();
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0].status).toBe("sending");
    expect(room.localParticipant.publishData).toHaveBeenCalledTimes(0);

    // Agent joins; queued message is flushed exactly once (even if event fires twice)
    await act(async () => {
      room.connectAgent();
      room.connectAgent();
      await Promise.resolve();
    });

    expect(result.current.isWaitingForAgent).toBe(false);
    expect(result.current.error).toBeNull();
    expect(result.current.entries[0].status).toBe("sent");
    expect(room.localParticipant.publishData).toHaveBeenCalledTimes(1);
    const call = room.localParticipant.publishData.mock.calls[0];
    expect(call?.[1]).toEqual({
      reliable: true,
      destinationIdentities: ["speak2eat-agent"],
      topic: TOPIC_CHAT,
    });
  });

  it("fails queued message with error if agent does not join before timeout", async () => {
    vi.useFakeTimers();
    try {
      const room = new FakeRoom();
      room.remoteParticipants.clear();

      const { result } = renderHook(() =>
        useChatHarness(room as unknown as Room, "sess-1", 1_000),
      );

      await act(async () => {
        await result.current.sendMessage("Show menu");
      });

      expect(result.current.isWaitingForAgent).toBe(true);
      expect(result.current.error).toBeNull();

      await act(async () => {
        vi.advanceTimersByTime(1_000);
      });

      expect(result.current.isWaitingForAgent).toBe(false);
      expect(result.current.error).toBe(
        "Could not send message. Check your connection and try again.",
      );
      expect(result.current.entries[0].status).toBe("failed");
      expect(room.localParticipant.publishData).toHaveBeenCalledTimes(0);
    } finally {
      vi.useRealTimers();
    }
  });
});
