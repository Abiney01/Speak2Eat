import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { StrictMode, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { TOPIC_CHAT_REPLY } from "./livekitData";
import { ORDERS_QUERY_KEY } from "./useOrders";
import { TOPIC_ORDER_RESULT } from "./useCheckout";
import { VoiceSessionProvider, useVoiceSession } from "./useVoiceSession";

const { mockRooms, MockRoom } = vi.hoisted(() => {
  const rooms: MockRoomType[] = [];
  class HoistedMockRoom {
    localParticipant = {
      identity: "user-1",
      publishData: vi.fn().mockResolvedValue(undefined),
      setMicrophoneEnabled: vi.fn().mockResolvedValue(undefined),
      unpublishTrack: vi.fn().mockResolvedValue(undefined),
      trackPublications: new Map(),
    };
    remoteParticipants = new Map<string, unknown>([
      [
        "speak2eat-agent",
        {
          identity: "speak2eat-agent",
          isAgent: true,
          kind: "agent",
          attributes: {},
        },
      ],
    ]);
    private listeners = new Map<unknown, Set<(...args: unknown[]) => void>>();
    private textStreamHandler:
      | ((reader: unknown, participantInfo: { identity: string }) => Promise<void>)
      | null = null;

    constructor() {
      rooms.push(this as unknown as MockRoomType);
    }

    on(event: unknown, cb: (...args: unknown[]) => void) {
      if (!this.listeners.has(event)) {
        this.listeners.set(event, new Set());
      }
      this.listeners.get(event)!.add(cb);
    }

    off(event: unknown, cb: (...args: unknown[]) => void) {
      this.listeners.get(event)?.delete(cb);
    }

    removeAllListeners() {
      this.listeners.clear();
    }

    registerTextStreamHandler(
      topic: string,
      handler: (reader: unknown, participantInfo: { identity: string }) => Promise<void>,
    ) {
      if (topic === "lk.transcription") {
        this.textStreamHandler = handler;
      }
    }

    unregisterTextStreamHandler(topic: string) {
      if (topic === "lk.transcription") {
        this.textStreamHandler = null;
      }
    }

    connect = vi.fn().mockResolvedValue(undefined);
    disconnect = vi.fn().mockResolvedValue(undefined);

    emitAgentData(topic: string, payload: unknown) {
      const encoded = new TextEncoder().encode(JSON.stringify(payload));
      const agent = {
        identity: "speak2eat-agent",
        isAgent: true,
        kind: "agent",
      };
      for (const cb of this.listeners.get("dataReceived") ?? []) {
        cb(encoded, agent, undefined, topic);
      }
    }

    triggerTextStream(segmentId: string, chunks: AsyncIterable<string>) {
      if (!this.textStreamHandler) {
        throw new Error("Text stream handler not registered");
      }
      const reader = Object.assign(chunks, {
        info: { id: segmentId, attributes: { "lk.segment_id": segmentId } },
      });
      return this.textStreamHandler(reader, { identity: "speak2eat-agent" });
    }

    emitTranscription(
      segments: Array<{
        id: string;
        text: string;
        final: boolean;
        firstReceivedTime?: number;
      }>,
      speakerIdentity = "speak2eat-agent",
    ) {
      const sender =
        speakerIdentity === this.localParticipant.identity
          ? { identity: speakerIdentity, isAgent: false, kind: "standard" }
          : { identity: speakerIdentity, isAgent: true, kind: "agent" };
      for (const cb of this.listeners.get("transcriptionReceived") ?? []) {
        cb(segments, sender);
      }
    }
  }
  type MockRoomType = HoistedMockRoom;
  return { mockRooms: rooms, MockRoom: HoistedMockRoom };
});

vi.mock("livekit-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("livekit-client")>();
  return {
    ...actual,
    Room: MockRoom,
  };
});

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <VoiceSessionProvider>{children}</VoiceSessionProvider>
      </QueryClientProvider>
    );
  };
}

describe("VoiceSessionProvider post-order clear", () => {
  beforeEach(() => {
    mockRooms.length = 0;
    vi.restoreAllMocks();
    vi.spyOn(api, "fetchLiveKitToken").mockResolvedValue({
      token: "lk-tok",
      url: "wss://livekit.example.com",
      room: "room-1",
      identity: "user-1",
      session_id: "sess-1",
    });
    vi.spyOn(api, "releaseLiveKitSession").mockResolvedValue(undefined);
  });

  it("clears chat log, typing/retry state, drops late old chunks, keeps mode, and accepts post-order reply & new message", async () => {
    const { result } = renderHook(() => useVoiceSession(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      await result.current.connect("chat");
    });

    const room = mockRooms[0];
    expect(result.current.mode).toBe("chat");

    // Send an old message and leave it thinking
    await act(async () => {
      await result.current.sendMessage("One masala dosa");
    });
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.isThinking).toBe(true);
    const oldMessageId = result.current.entries[0].id;

    // Non-placed statuses do NOT clear
    for (const status of ["failed", "rejected", "timeout", "ordering_disabled"] as const) {
      act(() => {
        room.emitAgentData(TOPIC_ORDER_RESULT, {
          status,
          message: `Order ${status}.`,
          order_ref: null,
        });
      });
      expect(result.current.entries).toHaveLength(1);
      expect(result.current.isThinking).toBe(true);
    }

    // Placed order clears log, typing/retry state, preserves mode & room
    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-1).",
        order_ref: "sim-1",
      });
    });

    expect(result.current.entries).toHaveLength(0);
    expect(result.current.isThinking).toBe(false);
    expect(result.current.isSending).toBe(false);
    expect(result.current.failedMessageId).toBeNull();
    expect(result.current.chatError).toBeNull();
    expect(result.current.mode).toBe("chat");
    expect(room.disconnect).not.toHaveBeenCalled();

    // Late chunk from old turn is dropped
    act(() => {
      room.emitAgentData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: oldMessageId,
        message_id: "late-old-rep",
        text: "Late old reply",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(0);

    // Late or unsolicited s2e.chat_reply after order_result is dropped silently
    act(() => {
      room.emitAgentData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: "sim-1",
        message_id: "placed-rep-1",
        text: "Practice order placed (sim-1).",
        final: true,
      });
      room.emitAgentData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: "order_placed",
        message_id: "placed-rep-2",
        text: "Order placed.",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(0);

    // New message after clear works normally
    await act(async () => {
      await result.current.sendMessage("One filter coffee");
    });
    const newMsgId = result.current.entries[0].id;
    act(() => {
      room.emitAgentData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: newMsgId,
        message_id: "new-rep-1",
        text: "Added Filter Coffee.",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(2);
    expect(result.current.entries[1].text).toBe("Added Filter Coffee.");
  });

  it("drops late voice transcription chunks from old turn after placed order while preserving voice mode", async () => {
    const { result } = renderHook(() => useVoiceSession(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      await result.current.connect("voice");
    });
    const room = mockRooms[0];
    expect(result.current.mode).toBe("voice");

    let releaseSecondChunk!: () => void;
    const secondChunkGate = new Promise<void>((resolve) => {
      releaseSecondChunk = resolve;
    });

    async function* oldVoiceStream() {
      yield "Old turn ";
      await secondChunkGate;
      yield "late chunk";
    }

    const streamPromise = room.triggerTextStream("seg-old", oldVoiceStream());
    await act(async () => {
      await Promise.resolve();
    });
    expect(result.current.entries.some((e) => e.text.includes("Old turn"))).toBe(true);

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Order placed (ord-1).",
        order_ref: "ord-1",
      });
    });
    expect(result.current.entries).toHaveLength(0);
    expect(result.current.mode).toBe("voice");

    releaseSecondChunk();
    await act(async () => {
      await streamPromise;
    });
    expect(result.current.entries).toHaveLength(0);
  });

  it("drops RoomEvent.TranscriptionReceived segments still streaming at clear time and accepts new ones after", async () => {
    const { result } = renderHook(() => useVoiceSession(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      await result.current.connect("voice");
    });
    const room = mockRooms[0];

    // Segment starts streaming before order_result
    act(() => {
      room.emitTranscription([
        {
          id: "seg-streaming",
          text: "Adding masala",
          final: false,
        },
      ]);
    });
    expect(result.current.entries).toHaveLength(1);

    // Placed order clears conversation
    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-2).",
        order_ref: "sim-2",
      });
    });
    expect(result.current.entries).toHaveLength(0);

    // Final update for the still-streaming segment must be dropped
    act(() => {
      room.emitTranscription([
        {
          id: "seg-streaming",
          text: "Adding masala dosa",
          final: true,
        },
      ]);
    });
    expect(result.current.entries).toHaveLength(0);

    // New segment after clear is accepted and shown
    act(() => {
      room.emitTranscription([
        {
          id: "seg-after-clear",
          text: "One filter coffee",
          final: true,
        },
      ]);
    });
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0].text).toBe("One filter coffee");
  });

  it("does not re-insert ORDER_PERSIST_FAILED_SPEECH spoken after placed in voice mode", async () => {
    const { result } = renderHook(() => useVoiceSession(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      await result.current.connect("voice");
    });
    const room = mockRooms[0];

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-3).",
        order_ref: "sim-3",
        history_saved: false,
      });
    });
    expect(result.current.entries).toHaveLength(0);

    async function* persistFailedStream() {
      yield "Your order was placed, ";
      yield "but I couldn't save it to your order history.";
    }

    await act(async () => {
      await room.triggerTextStream("seg-persist-fail", persistFailedStream());
    });
    expect(result.current.entries).toHaveLength(0);

    // Normal voice turn after that still appears
    act(() => {
      room.emitTranscription([
        {
          id: "seg-next-turn",
          text: "Start a new order",
          final: true,
        },
      ]);
    });
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0].text).toBe("Start a new order");
  });

  it("resets persist-failure suppression on a new user turn so the next reply is not suppressed", async () => {
    const { result } = renderHook(() => useVoiceSession(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      await result.current.connect("voice");
    });
    const room = mockRooms[0];

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-4).",
        order_ref: "sim-4",
        history_saved: false,
      });
    });

    // User starts a new turn before any persist-failure speech arrives
    act(() => {
      room.emitTranscription(
        [{ id: "user-next", text: "One idli", final: true }],
        "user-1",
      );
    });
    expect(result.current.entries).toHaveLength(1);

    // Subsequent agent reply starting with the same prefix is NOT suppressed
    act(() => {
      room.emitTranscription([
        {
          id: "agent-next",
          text: "Your order was placed, and now I added one idli.",
          final: true,
        },
      ]);
    });
    expect(result.current.entries).toHaveLength(2);
    expect(result.current.entries[1].text).toBe(
      "Your order was placed, and now I added one idli.",
    );
  });

  it("clears conversation entries and chat state on disconnect", async () => {
    const { result } = renderHook(() => useVoiceSession(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      await result.current.connect("chat");
    });

    await act(async () => {
      await result.current.sendMessage("One masala dosa");
    });
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.isThinking).toBe(true);

    act(() => {
      result.current.disconnect();
    });

    expect(result.current.entries).toHaveLength(0);
    expect(result.current.isThinking).toBe(false);
    expect(result.current.isSending).toBe(false);
    expect(result.current.state).toBe("disconnected");
  });
});

describe("VoiceSessionProvider post-order redirect timer", () => {
  beforeEach(() => {
    mockRooms.length = 0;
    vi.restoreAllMocks();
    vi.useFakeTimers();
    vi.spyOn(api, "fetchLiveKitToken").mockResolvedValue({
      token: "lk-tok",
      url: "wss://livekit.example.com",
      room: "room-1",
      identity: "user-1",
      session_id: "sess-1",
    });
    vi.spyOn(api, "releaseLiveKitSession").mockResolvedValue(undefined);
  });

  it("keeps banner at 1.9s, invalidates orders, and fires redirect handler once at 2s", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>
        <VoiceSessionProvider>{children}</VoiceSessionProvider>
      </QueryClientProvider>
    );

    const { result } = renderHook(() => useVoiceSession(), { wrapper });
    await act(async () => {
      await result.current.connect("chat");
    });

    const redirectHandler = vi.fn();
    act(() => {
      result.current.registerOrderRedirectHandler(redirectHandler);
    });

    act(() => {
      mockRooms[0].emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-10).",
        order_ref: "sim-10",
      });
    });

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ORDERS_QUERY_KEY });

    act(() => {
      vi.advanceTimersByTime(1900);
    });
    expect(redirectHandler).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(100);
    });
    expect(redirectHandler).toHaveBeenCalledTimes(1);
    expect(redirectHandler).toHaveBeenCalledWith("sim-10");
    vi.useRealTimers();
  });

  it("fires redirect exactly once under StrictMode and cancels on unmount or Home nav", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <StrictMode>
        <QueryClientProvider client={queryClient}>
          <VoiceSessionProvider>{children}</VoiceSessionProvider>
        </QueryClientProvider>
      </StrictMode>
    );

    const { result, unmount } = renderHook(() => useVoiceSession(), { wrapper });
    await act(async () => {
      await result.current.connect("voice");
    });

    const redirectHandler = vi.fn();
    act(() => {
      result.current.registerOrderRedirectHandler(redirectHandler);
    });

    const activeRoom = mockRooms[mockRooms.length - 1];
    act(() => {
      activeRoom.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Order confirmed.",
        order_ref: "ord-1",
      });
    });
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(redirectHandler).toHaveBeenCalledTimes(1);

    // Second order cancelled by unmount before 2s
    act(() => {
      activeRoom.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Order confirmed.",
        order_ref: "ord-2",
      });
    });
    unmount();
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(redirectHandler).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });

  it("cancels timer on cancelOrderRedirect, starts no timer on non-placed statuses, and warns if no handler", async () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { result } = renderHook(() => useVoiceSession(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      await result.current.connect("chat");
    });
    const room = mockRooms[0];

    // Non-placed statuses start no timer
    for (const status of ["failed", "rejected", "timeout", "ordering_disabled"] as const) {
      act(() => {
        room.emitAgentData(TOPIC_ORDER_RESULT, {
          status,
          message: `Order ${status}.`,
          order_ref: null,
        });
      });
    }
    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(warnSpy).not.toHaveBeenCalled();

    // Placed without handler logs warning at 2s (no payload)
    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed.",
        order_ref: "sim-11",
      });
    });
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(warnSpy).toHaveBeenCalledTimes(1);

    // Placed then cancelled within 2s (e.g. navigating Home or View orders now) never fires
    const handler = vi.fn();
    act(() => {
      result.current.registerOrderRedirectHandler(handler);
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed.",
        order_ref: "sim-12",
      });
    });
    act(() => {
      vi.advanceTimersByTime(1000);
      result.current.cancelOrderRedirect();
      vi.advanceTimersByTime(1500);
    });
    expect(handler).not.toHaveBeenCalled();
    vi.useRealTimers();
  });
});
