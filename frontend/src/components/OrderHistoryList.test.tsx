import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { OrderRecord } from "../api";
import { OrderHistoryList } from "./OrderHistoryList";

function renderOrderHistory() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <OrderHistoryList />
    </QueryClientProvider>,
  );
}

function makeOrder(id: number): OrderRecord {
  return {
    id,
    provider: id % 2 === 0 ? "ZOMATO" : "SWIGGY",
    provider_order_ref: `REF-${id}`,
    status: "ORDER_CONFIRMED",
    total: 340,
    placed_at: "2026-12-01T12:00:00Z",
    items: [
      { id: id * 10 + 1, name: `Masala Dosa ${id}`, quantity: 2, price: 140 },
      { id: id * 10 + 2, name: "Filter Coffee", quantity: 1, price: 60 },
    ],
  };
}

describe("OrderHistoryList", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("shows Skeleton while loading and EmptyState when no orders", async () => {
    let resolveOrders!: (value: api.OrderListResponse) => void;
    vi.spyOn(api, "fetchOrders").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveOrders = resolve;
        }),
    );

    renderOrderHistory();
    expect(screen.getByLabelText("Loading orders")).toBeInTheDocument();

    resolveOrders({ items: [], total: 0, limit: 10, offset: 0 });
    expect(await screen.findByText("No orders yet")).toBeInTheDocument();
  });

  it("shows error state with Retry and recovers on click", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi
      .spyOn(api, "fetchOrders")
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce({
        items: [makeOrder(1)],
        total: 1,
        limit: 10,
        offset: 0,
      });

    renderOrderHistory();
    expect(
      await screen.findByText("Unable to load order history."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText(/Swiggy/)).toBeInTheDocument();
    expect(screen.getByText("#REF-1")).toBeInTheDocument();
    expect(screen.getByText("₹340")).toBeInTheDocument();
    expect(screen.getByText(/Order confirmed/)).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it("caps at 10 orders and loads more on Show more", async () => {
    const user = userEvent.setup();
    const firstTen = Array.from({ length: 10 }, (_, idx) => makeOrder(idx + 1));
    const twelve = Array.from({ length: 12 }, (_, idx) => makeOrder(idx + 1));

    const fetchSpy = vi
      .spyOn(api, "fetchOrders")
      .mockResolvedValueOnce({ items: firstTen, total: 12, limit: 10, offset: 0 })
      .mockResolvedValueOnce({ items: twelve, total: 12, limit: 20, offset: 0 });

    renderOrderHistory();
    expect(await screen.findByText(/Masala Dosa 10/)).toBeInTheDocument();
    expect(screen.queryByText(/Masala Dosa 11/)).not.toBeInTheDocument();

    const loadMore = screen.getByRole("button", { name: "Load more" });
    await user.click(loadMore);

    expect(await screen.findByText(/Masala Dosa 12/)).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenLastCalledWith(20, 0);
  });

  it("shows Practice badge for SIMULATED orders", async () => {
    vi.spyOn(api, "fetchOrders").mockResolvedValueOnce({
      items: [{ ...makeOrder(1), status: "SIMULATED" }],
      total: 1,
      limit: 10,
      offset: 0,
    });

    renderOrderHistory();
    expect(await screen.findByText("Practice")).toBeInTheDocument();
  });
});
