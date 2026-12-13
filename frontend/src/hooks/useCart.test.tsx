import { act, renderHook } from "@testing-library/react";
import { ParticipantKind, RoomEvent, type Room } from "livekit-client";
import { describe, expect, it } from "vitest";
import { TOPIC_CART, useCart, type CartState } from "./useCart";
import { TOPIC_ORDER_RESULT } from "./useCheckout";

type DataListener = (...args: unknown[]) => void;

class FakeRoom {
  localParticipant = { identity: "user-1" };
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

  emitData(
    payload: unknown,
    options: {
      topic?: string;
      identity?: string;
      isAgent?: boolean;
      kind?: ParticipantKind;
    } = {},
  ) {
    const encoded = new TextEncoder().encode(JSON.stringify(payload));
    const participant = options.identity
      ? {
          identity: options.identity,
          isAgent: options.isAgent ?? false,
          kind: options.kind ?? ParticipantKind.STANDARD,
        }
      : undefined;
    for (const cb of this.listeners) {
      cb(encoded, participant, undefined, options.topic);
    }
  }
}

const SAMPLE_CART_V1: CartState = {
  version: 1,
  provider: "mock",
  items: [{ id: "dosa-masala", name: "Masala Dosa", qty: 1, price: 14000 }],
  subtotal: 14000,
  fees: 3000,
  total: 17000,
  summary_hash: "abc123",
  changed_since_heard: false,
};

describe("useCart", () => {
  it("accepts newer s2e.cart messages from the agent and ignores stale versions", () => {
    const room = new FakeRoom();
    const { result } = renderHook(() => useCart(room as unknown as Room));

    expect(result.current).toBeNull();

    act(() => {
      room.emitData(SAMPLE_CART_V1, {
        topic: TOPIC_CART,
        identity: "speak2eat-agent",
        isAgent: true,
        kind: ParticipantKind.AGENT,
      });
    });
    expect(result.current).toEqual(SAMPLE_CART_V1);

    // Same version is ignored
    act(() => {
      room.emitData(
        { ...SAMPLE_CART_V1, total: 99900 },
        {
          topic: TOPIC_CART,
          identity: "speak2eat-agent",
          isAgent: true,
          kind: ParticipantKind.AGENT,
        },
      );
    });
    expect(result.current?.total).toBe(17000);

    // Older version is ignored
    act(() => {
      room.emitData(
        { ...SAMPLE_CART_V1, version: 0, total: 5000 },
        {
          topic: TOPIC_CART,
          identity: "speak2eat-agent",
          isAgent: true,
          kind: ParticipantKind.AGENT,
        },
      );
    });
    expect(result.current?.total).toBe(17000);

    // Newer version updates cart
    const v2: CartState = { ...SAMPLE_CART_V1, version: 2, total: 31000 };
    act(() => {
      room.emitData(v2, {
        topic: TOPIC_CART,
        identity: "speak2eat-agent",
        isAgent: true,
        kind: ParticipantKind.AGENT,
      });
    });
    expect(result.current).toEqual(v2);
  });

  it("ignores s2e.cart messages from non-agent senders", () => {
    const room = new FakeRoom();
    const { result } = renderHook(() => useCart(room as unknown as Room));

    act(() => {
      room.emitData(SAMPLE_CART_V1, {
        topic: TOPIC_CART,
        identity: "user-1",
        isAgent: false,
        kind: ParticipantKind.STANDARD,
      });
      room.emitData(SAMPLE_CART_V1, {
        topic: TOPIC_CART,
        identity: "other-user",
        isAgent: false,
        kind: ParticipantKind.STANDARD,
      });
      room.emitData(SAMPLE_CART_V1, {
        topic: TOPIC_CART,
      });
    });

    expect(result.current).toBeNull();
  });

  it("clears cart on placed s2e.order_result and keeps it on failed or timeout", () => {
    const room = new FakeRoom();
    const { result } = renderHook(() => useCart(room as unknown as Room));

    act(() => {
      room.emitData(SAMPLE_CART_V1, {
        topic: TOPIC_CART,
        identity: "speak2eat-agent",
        isAgent: true,
        kind: ParticipantKind.AGENT,
      });
    });
    expect(result.current).toEqual(SAMPLE_CART_V1);

    for (const status of ["failed", "timeout", "ordering_disabled"] as const) {
      act(() => {
        room.emitData(
          { status, message: `Order ${status}.`, order_ref: null },
          {
            topic: TOPIC_ORDER_RESULT,
            identity: "speak2eat-agent",
            isAgent: true,
            kind: ParticipantKind.AGENT,
          },
        );
      });
      expect(result.current).toEqual(SAMPLE_CART_V1);
    }

    act(() => {
      room.emitData(
        { status: "placed", message: "Practice order placed.", order_ref: "sim-1" },
        {
          topic: TOPIC_ORDER_RESULT,
          identity: "speak2eat-agent",
          isAgent: true,
          kind: ParticipantKind.AGENT,
        },
      );
    });
    expect(result.current).toBeNull();
  });
});
