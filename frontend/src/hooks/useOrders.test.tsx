import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { ParticipantKind, RoomEvent, type Room } from "livekit-client";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { TOPIC_ORDER_RESULT, useCheckout } from "./useCheckout";
import { useOrders } from "./useOrders";

class FakeRoom {
  localParticipant = {
    identity: "user-1",
    publishData: vi.fn().mockResolvedValue(undefined),
  };
  remoteParticipants = new Map();
  private listeners = new Set<(...args: unknown[]) => void>();

  on(event: RoomEvent, cb: (...args: unknown[]) => void) {
    if (event === RoomEvent.DataReceived) this.listeners.add(cb);
  }

  off(event: RoomEvent, cb: (...args: unknown[]) => void) {
    if (event === RoomEvent.DataReceived) this.listeners.delete(cb);
  }

  emitOrderPlaced() {
    const encoded = new TextEncoder().encode(
      JSON.stringify({
        status: "placed",
        message: "Practice order placed (sim-99).",
        order_ref: "sim-99",
        history_saved: true,
      }),
    );
    const agent = {
      identity: "speak2eat-agent",
      isAgent: true,
      kind: ParticipantKind.AGENT,
    };
    for (const cb of this.listeners) {
      cb(encoded, agent, undefined, TOPIC_ORDER_RESULT);
    }
  }
}

describe("useOrders invalidation", () => {
  it("invalidates orders query when s2e.order_result status is placed", async () => {
    const fetchSpy = vi
      .spyOn(api, "fetchOrders")
      .mockResolvedValue({ items: [], next_cursor: null, has_more: false });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );

    const room = new FakeRoom();
    const { result } = renderHook(
      () => ({
        orders: useOrders("42"),
        checkout: useCheckout(room as unknown as Room),
      }),
      { wrapper },
    );

    await waitFor(() => expect(result.current.orders.isSuccess).toBe(true));
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    act(() => {
      room.emitOrderPlaced();
    });

    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(2));
  });
});
