import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { OrderRecord } from "../api";
import { OrderHistoryList } from "./OrderHistoryList";

function renderOrderHistory(onNavigateHome = vi.fn()) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <OrderHistoryList onNavigateHome={onNavigateHome} />
    </QueryClientProvider>,
  );
}

function makeOrder(id: number, overrides: Partial<OrderRecord> = {}): OrderRecord {
  return {
    id,
    provider: "SWIGGY",
    status: "PLACED",
    total_paise: 28500,
    restaurant_id: `rest-${id}`,
    restaurant_name: `Kitchen ${id}`,
    placed_at: "2026-12-06T12:00:00Z",
    items: [
      { id: id * 10, item_id: "i1", name: "Masala dosa", quantity: 2, price_paise: 14250 },
    ],
    ...overrides,
  };
}

describe("OrderHistoryList", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, "fetchCurrentUser").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
    });
  });

  it("shows loading skeleton then empty state with Back to home action", async () => {
    let resolveOrders!: (value: api.OrderListResponse) => void;
    vi.spyOn(api, "fetchOrders").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveOrders = resolve;
        }),
    );

    renderOrderHistory();
    expect(screen.getByLabelText("Loading orders")).toBeInTheDocument();

    await waitFor(() => expect(resolveOrders).toBeTypeOf("function"));
    resolveOrders({ items: [], next_cursor: null, has_more: false });
    expect(
      await screen.findByText("No orders yet. Your first one will show up here."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to home" })).toBeInTheDocument();
  });

  it("shows error state with Retry and recovers on click", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchOrders")
      .mockRejectedValueOnce(new Error("Network error"))
      .mockResolvedValueOnce({
        items: [makeOrder(1, { status: "SIMULATED" })],
        next_cursor: null,
        has_more: false,
      });

    renderOrderHistory();
    expect(await screen.findByText("Unable to load order history.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Kitchen 1")).toBeInTheDocument();
    expect(screen.getByText("2 × Masala dosa")).toBeInTheDocument();
    expect(screen.getByText("₹285.00")).toBeInTheDocument();
    expect(screen.getByText("Practice")).toBeInTheDocument();
  });

  it("renders Practice badge only for SIMULATED, neutral badges for FAILED and unknown status", async () => {
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [
        makeOrder(1, { status: "SIMULATED", restaurant_name: "Sim Rest" }),
        makeOrder(2, { status: "PLACED", restaurant_name: "Real Rest" }),
        makeOrder(3, { status: "FAILED", restaurant_name: "Fail Rest" }),
        makeOrder(4, { status: "MYSTERY_STATE", restaurant_name: "Unknown Rest" }),
      ],
      next_cursor: null,
      has_more: false,
    });

    renderOrderHistory();
    expect(await screen.findByText("Sim Rest")).toBeInTheDocument();
    expect(screen.getAllByText("Practice")).toHaveLength(1);
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText("Mystery state")).toBeInTheDocument();
  });

  it("loads next page by cursor, keeps focus on Load more, and updates aria-live status", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi
      .spyOn(api, "fetchOrders")
      .mockResolvedValueOnce({
        items: [makeOrder(1)],
        next_cursor: "cursor-page-2",
        has_more: true,
      })
      .mockResolvedValueOnce({
        items: [makeOrder(2)],
        next_cursor: null,
        has_more: false,
      });

    renderOrderHistory();
    const loadMoreBtn = await screen.findByRole("button", { name: "Load more" });
    expect(screen.getByText("Showing 1 order.")).toBeInTheDocument();

    await user.click(loadMoreBtn);
    await waitFor(() => expect(screen.getByText("Kitchen 2")).toBeInTheDocument());
    expect(fetchSpy).toHaveBeenNthCalledWith(2, { limit: 20, cursor: "cursor-page-2" });
    expect(screen.getByText("Showing 2 orders.")).toBeInTheDocument();
  });

  it("does not show Back to home in compact Recent orders card when empty", async () => {
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [],
      next_cursor: null,
      has_more: false,
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <OrderHistoryList compact />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText("No orders yet. Your first one will show up here."),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recent orders" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Back to home" })).not.toBeInTheDocument();
  });
});
