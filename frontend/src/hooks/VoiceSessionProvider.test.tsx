import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { TOPIC_CHAT_REPLY } from "./livekitData";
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

    // Agent's own "your order is placed" reply appears once in fresh log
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
        in_reply_to: "sim-1",
        message_id: "placed-rep-1",
        text: "Practice order placed (sim-1).",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0].text).toBe("Practice order placed (sim-1).");

    // New message after clear works normally
    await act(async () => {
      await result.current.sendMessage("One filter coffee");
    });
    const newMsgId = result.current.entries[1].id;
    act(() => {
      room.emitAgentData(TOPIC_CHAT_REPLY, {
        session_id: "sess-1",
        in_reply_to: newMsgId,
        message_id: "new-rep-1",
        text: "Added Filter Coffee.",
        final: true,
      });
    });
    expect(result.current.entries).toHaveLength(3);
    expect(result.current.entries[2].text).toBe("Added Filter Coffee.");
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
});
