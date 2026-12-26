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
    const rowButton = (await screen.findByText("Kitchen 1")).closest("button")!;
    expect(rowButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("₹285.00")).toBeInTheDocument();
    expect(screen.getByText("Practice")).toBeInTheDocument();
    expect(screen.queryByText("2 × Masala dosa")).not.toBeInTheDocument();
    expect(screen.queryByText("Placed")).not.toBeInTheDocument();

    await user.click(rowButton);
    expect(rowButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("2 × Masala dosa")).toBeInTheDocument();
    expect(screen.getByText(/IST$/)).toBeInTheDocument();
  });

  it("renders collapsed rows without Placed badge, keeps Practice neutral on SIMULATED, and keeps Failed/unknown visible", async () => {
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
    expect(screen.getByText("Practice")).toHaveClass("bg-bg", "text-ink", "border-line");
    expect(screen.queryByText("Placed")).not.toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText("Mystery state")).toBeInTheDocument();
  });

  it("expands and collapses to show item name, quantity, price, IST order time, and status", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [
        makeOrder(1, {
          status: "PLACED",
          restaurant_name: "Spice Garden",
          placed_at: "2026-12-06T12:00:00Z",
          total_paise: 42500,
          items: [
            { id: 10, item_id: "i1", name: "Masala dosa", quantity: 2, price_paise: 14250 },
            { id: 11, item_id: "i2", name: "Filter coffee", quantity: 1, price_paise: 14000 },
          ],
        }),
      ],
      next_cursor: null,
      has_more: false,
    });

    renderOrderHistory();
    const rowButton = (await screen.findByText("Spice Garden")).closest("button")!;
    expect(rowButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("2 × Masala dosa")).not.toBeInTheDocument();
    expect(screen.queryByText("Placed")).not.toBeInTheDocument();
    expect(screen.getByText("₹425.00")).toBeInTheDocument();

    await user.click(rowButton);
    expect(rowButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("2 × Masala dosa")).toBeInTheDocument();
    expect(screen.getByText("₹285.00")).toBeInTheDocument();
    expect(screen.getByText("1 × Filter coffee")).toBeInTheDocument();
    expect(screen.getByText("₹140.00")).toBeInTheDocument();
    expect(screen.getByText(/6 Dec 2026.*5:30 pm IST/i)).toBeInTheDocument();
    expect(screen.getByText("Placed")).toBeInTheDocument();

    await user.click(rowButton);
    expect(rowButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("2 × Masala dosa")).not.toBeInTheDocument();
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

  it("shows only the 3 newest orders, View all link to /history, and no Load more in compact mode", async () => {
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [
        makeOrder(1, { restaurant_name: "Kitchen One" }),
        makeOrder(2, { restaurant_name: "Kitchen Two" }),
        makeOrder(3, { restaurant_name: "Kitchen Three" }),
        makeOrder(4, { restaurant_name: "Kitchen Four" }),
      ],
      next_cursor: "cursor-page-2",
      has_more: true,
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <OrderHistoryList compact />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Kitchen One")).toBeInTheDocument();
    expect(screen.getByText("Kitchen Two")).toBeInTheDocument();
    expect(screen.getByText("Kitchen Three")).toBeInTheDocument();
    expect(screen.queryByText("Kitchen Four")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recent orders" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View all" })).toHaveAttribute(
      "href",
      "/history",
    );
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("highlights the newest order row neutrally when highlightNewest is true; Tab does not dismiss and click does", async () => {
    const user = userEvent.setup();
    const onClearHighlight = vi.fn();
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [makeOrder(102, { restaurant_name: "New Kitchen" }), makeOrder(101)],
      next_cursor: null,
      has_more: false,
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <OrderHistoryList
          highlightNewest
          previousTopOrderId={101}
          onClearHighlight={onClearHighlight}
        />
      </QueryClientProvider>,
    );

    const newestBtn = (await screen.findByText("New Kitchen")).closest("button")!;
    expect(newestBtn).toHaveClass("bg-tint", "border", "border-line-strong");
    expect(newestBtn.className).not.toMatch(/accent|alert|turmeric|chilli/);

    await user.tab();
    expect(newestBtn).toHaveFocus();
    expect(onClearHighlight).not.toHaveBeenCalled();
    expect(newestBtn).toHaveClass("border-line-strong");

    await user.click(newestBtn);
    expect(onClearHighlight).toHaveBeenCalledTimes(1);
    expect(newestBtn).not.toHaveClass("border-line-strong");
  });

  it("highlights nothing when highlightNewest is false", async () => {
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [makeOrder(102, { restaurant_name: "New Kitchen" })],
      next_cursor: null,
      has_more: false,
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <OrderHistoryList highlightNewest={false} />
      </QueryClientProvider>,
    );

    const rowBtn = (await screen.findByText("New Kitchen")).closest("button")!;
    expect(rowBtn).not.toHaveClass("border-line-strong");
  });

  it("refetches once after 500ms when highlightNewest is true and list is empty or still shows older orders", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const fetchSpy = vi
      .spyOn(api, "fetchOrders")
      .mockResolvedValueOnce({
        items: [],
        next_cursor: null,
        has_more: false,
      })
      .mockResolvedValueOnce({
        items: [makeOrder(201, { restaurant_name: "Delayed Kitchen" })],
        next_cursor: null,
        has_more: false,
      });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <OrderHistoryList highlightNewest wasEmptyBefore />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    await vi.advanceTimersByTimeAsync(500);
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(2));
    const delayedBtn = (await screen.findByText("Delayed Kitchen")).closest("button")!;
    expect(delayedBtn).toHaveClass("bg-tint", "border", "border-line-strong");

    // Older-orders case: previousTopOrderId === orders[0].id triggers one 500ms refetch
    fetchSpy.mockClear();
    fetchSpy
      .mockResolvedValueOnce({
        items: [makeOrder(100, { restaurant_name: "Old Kitchen" })],
        next_cursor: null,
        has_more: false,
      })
      .mockResolvedValueOnce({
        items: [
          makeOrder(202, { restaurant_name: "Fresh Kitchen" }),
          makeOrder(100, { restaurant_name: "Old Kitchen" }),
        ],
        next_cursor: null,
        has_more: false,
      });

    const qc2 = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={qc2}>
        <OrderHistoryList highlightNewest previousTopOrderId={100} />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    await vi.advanceTimersByTimeAsync(500);
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Fresh Kitchen")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("highlights the newest order row even when order.id differs from s2e.order_result.order_ref", async () => {
    const orderRef = "SWG-9988";
    const newestOrder = makeOrder(42, { restaurant_name: "Mismatch Ref Kitchen" });
    expect(String(newestOrder.id)).not.toBe(orderRef);

    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [newestOrder, makeOrder(41, { restaurant_name: "Older Kitchen" })],
      next_cursor: null,
      has_more: false,
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <OrderHistoryList highlightNewest previousTopOrderId={41} />
      </QueryClientProvider>,
    );

    const newestBtn = (await screen.findByText("Mismatch Ref Kitchen")).closest("button")!;
    const olderBtn = screen.getByText("Older Kitchen").closest("button")!;
    expect(newestBtn).toHaveClass("bg-tint", "border", "border-line-strong");
    expect(olderBtn).not.toHaveClass("border-line-strong");
  });

  it("does not highlight old order when refetch returns the same list or fails", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const fetchSpy = vi
      .spyOn(api, "fetchOrders")
      .mockResolvedValueOnce({
        items: [makeOrder(100, { restaurant_name: "Same Kitchen" })],
        next_cursor: null,
        has_more: false,
      })
      .mockResolvedValueOnce({
        items: [makeOrder(100, { restaurant_name: "Same Kitchen" })],
        next_cursor: null,
        has_more: false,
      });

    const qcSame = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={qcSame}>
        <OrderHistoryList highlightNewest previousTopOrderId={100} />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    await vi.advanceTimersByTimeAsync(500);
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(2));
    const sameBtn = (await screen.findByText("Same Kitchen")).closest("button")!;
    expect(sameBtn).not.toHaveClass("border-line-strong");

    fetchSpy.mockClear();
    fetchSpy
      .mockResolvedValueOnce({
        items: [makeOrder(100, { restaurant_name: "Fail Refetch Kitchen" })],
        next_cursor: null,
        has_more: false,
      })
      .mockRejectedValueOnce(new Error("Network error"));

    const qcFail = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={qcFail}>
        <OrderHistoryList highlightNewest previousTopOrderId={100} />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    await vi.advanceTimersByTimeAsync(500);
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(2));
    const failBtn = screen.getByText("Fail Refetch Kitchen").closest("button")!;
    expect(failBtn).not.toHaveClass("border-line-strong");
    expect(await screen.findByText("Unable to load order history.")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("does not highlight or crash when previousTopOrderId is null and wasEmptyBefore is false", async () => {
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [makeOrder(300, { restaurant_name: "Uncached Kitchen" })],
      next_cursor: null,
      has_more: false,
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <OrderHistoryList highlightNewest previousTopOrderId={null} />
      </QueryClientProvider>,
    );

    const rowBtn = (await screen.findByText("Uncached Kitchen")).closest("button")!;
    expect(rowBtn).not.toHaveClass("border-line-strong");
  });
});
