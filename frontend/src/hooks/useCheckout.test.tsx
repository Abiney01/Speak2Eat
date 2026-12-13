import { act, renderHook } from "@testing-library/react";
import { ParticipantKind, RoomEvent, type Room } from "livekit-client";
import { describe, expect, it, vi } from "vitest";
import {
  TOPIC_CANCEL,
  TOPIC_CHECKOUT,
  TOPIC_CONFIRM,
  TOPIC_ORDER_RESULT,
  useCheckout,
} from "./useCheckout";

type DataListener = (...args: unknown[]) => void;

class FakeRoom {
  localParticipant = {
    identity: "user-1",
    publishData: vi.fn().mockResolvedValue(undefined),
  };
  remoteParticipants = new Map();
  private listeners = new Set<DataListener>();

  on(event: RoomEvent, cb: DataListener) {
    if (event === RoomEvent.DataReceived) {
      this.listeners.add(cb);
    }
  }

  off(event: RoomEvent, cb: DataListener) {
    if (event === RoomEvent.DataReceived) {
      this.listeners.delete(cb);
    }
  }

  emitAgentData(topic: string, payload: unknown) {
    const encoded = new TextEncoder().encode(JSON.stringify(payload));
    const agent = {
      identity: "speak2eat-agent",
      isAgent: true,
      kind: ParticipantKind.AGENT,
    };
    for (const cb of this.listeners) {
      cb(encoded, agent, undefined, topic);
    }
  }
}

describe("useCheckout", () => {
  it("handles checkout -> confirm -> practice result and checkout -> cancel", async () => {
    const room = new FakeRoom();
    const { result } = renderHook(() => useCheckout(room as unknown as Room));

    act(() => {
      room.emitAgentData(TOPIC_CHECKOUT, {
        confirm_token: "tok-1",
        session_id: "sess-1",
        expires_at: Date.now() + 120_000,
        summary_hash: "hash-1",
        summary_text: "Your cart has 1 Masala Dosa, total rupees 170.",
      });
    });

    expect(result.current.checkout?.confirm_token).toBe("tok-1");

    await act(async () => {
      await result.current.sendConfirm();
    });

    const confirmCall = room.localParticipant.publishData.mock.calls.at(-1);
    expect(confirmCall?.[1]).toEqual({
      reliable: true,
      destinationIdentities: ["speak2eat-agent"],
      topic: TOPIC_CONFIRM,
    });
    expect(JSON.parse(new TextDecoder().decode(confirmCall?.[0] as Uint8Array))).toEqual({
      type: "confirm",
      confirm_token: "tok-1",
      session_id: "sess-1",
    });

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "ordering_disabled",
        message: "Ordering is disabled in this environment.",
        order_ref: null,
      });
    });
    expect(result.current.orderResult?.status).toBe("ordering_disabled");

    await act(async () => {
      await result.current.sendCancel();
    });
    const cancelCall = room.localParticipant.publishData.mock.calls.at(-1);
    expect(cancelCall?.[1]).toEqual({
      reliable: true,
      destinationIdentities: ["speak2eat-agent"],
      topic: TOPIC_CANCEL,
    });
    expect(JSON.parse(new TextDecoder().decode(cancelCall?.[0] as Uint8Array))).toEqual({
      type: "cancel",
      session_id: "sess-1",
    });
    expect(result.current.checkout).toBeNull();
  });

  it("clears stored checkout on placed, and keeps it on failed or timeout", () => {
    const room = new FakeRoom();
    const { result } = renderHook(() => useCheckout(room as unknown as Room));

    act(() => {
      room.emitAgentData(TOPIC_CHECKOUT, {
        confirm_token: "tok-2",
        session_id: "sess-1",
        expires_at: Date.now() + 120_000,
        summary_hash: "hash-2",
        summary_text: "Your cart has 1 Idli, total rupees 90.",
      });
    });
    expect(result.current.checkout?.confirm_token).toBe("tok-2");

    for (const status of ["failed", "timeout"] as const) {
      act(() => {
        room.emitAgentData(TOPIC_ORDER_RESULT, {
          status,
          message: `Order ${status}.`,
          order_ref: null,
        });
      });
      expect(result.current.checkout?.confirm_token).toBe("tok-2");
    }

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-1).",
        order_ref: "sim-1",
      });
    });
    expect(result.current.checkout).toBeNull();
    expect(result.current.orderResult?.status).toBe("placed");
  });

  it("parses history_saved defensively for true, false, missing, and garbage values", () => {
    const room = new FakeRoom();
    const { result } = renderHook(() => useCheckout(room as unknown as Room));

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-1).",
        order_ref: "sim-1",
        history_saved: true,
      });
    });
    expect(result.current.orderResult?.history_saved).toBe(true);

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-2).",
        order_ref: "sim-2",
        history_saved: false,
      });
    });
    expect(result.current.orderResult?.history_saved).toBe(false);

    act(() => {
      room.emitAgentData(TOPIC_ORDER_RESULT, {
        status: "placed",
        message: "Practice order placed (sim-3).",
        order_ref: "sim-3",
      });
    });
    expect(result.current.orderResult?.history_saved).toBeUndefined();

    for (const bad of ["false", 123, null]) {
      act(() => {
        room.emitAgentData(TOPIC_ORDER_RESULT, {
          status: "placed",
          message: "Practice order placed (sim-4).",
          order_ref: "sim-4",
          history_saved: bad,
        });
      });
      expect(result.current.orderResult?.history_saved).toBeUndefined();
    }
  });
});
