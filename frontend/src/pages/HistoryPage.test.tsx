import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import * as api from "../api";
import * as useCheckoutHook from "../hooks/useCheckout";
import * as useVoiceSessionHook from "../hooks/useVoiceSession";

describe("/history route and auth/operator guards", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.pushState({}, "", "/history");
  });

  it("shows OperatorPage when no operator is selected even at /history", async () => {
    vi.spyOn(api, "fetchCurrentUser").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
    });
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
      name: "Abiney",
      phone: null,
    });
    vi.spyOn(api, "fetchOperators").mockResolvedValue([
      { provider: "SWIGGY", connected: false, mode: "mock", label: "Swiggy" },
    ]);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>,
    );

    expect(await screen.findByText(/Choose an operator/i)).toBeInTheDocument();
  });

  it("renders HistoryPage at /history when authenticated and operator connected", async () => {
    vi.spyOn(api, "fetchCurrentUser").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
    });
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
      name: "Abiney",
      phone: null,
    });
    vi.spyOn(api, "fetchOperators").mockResolvedValue([
      { provider: "SWIGGY", connected: true, mode: "mock", label: "Swiggy" },
    ]);
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [
        {
          id: 7,
          provider: "SWIGGY",
          status: "SIMULATED",
          total_paise: 28500,
          restaurant_id: "rest-1",
          restaurant_name: "Dakshin Spice",
          placed_at: "2026-12-06T12:00:00Z",
          items: [
            { id: 70, item_id: "i1", name: "Masala dosa", quantity: 2, price_paise: 14250 },
          ],
        },
      ],
      next_cursor: null,
      has_more: false,
    });

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>,
    );

    expect(await screen.findByRole("heading", { name: "Order history" })).toBeInTheDocument();
    expect(await screen.findByText("Dakshin Spice")).toBeInTheDocument();
    expect(screen.getByText("₹285.00")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to home" })).toBeInTheDocument();
  });

  it("does not re-highlight on /history -> / -> /history, and highlights a second placed order in the same session", async () => {
    const user = userEvent.setup();
    window.history.pushState({}, "", "/");

    vi.spyOn(api, "fetchCurrentUser").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
    });
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
      name: "Abiney",
      phone: null,
    });
    vi.spyOn(api, "fetchOperators").mockResolvedValue([
      { provider: "SWIGGY", connected: true, mode: "mock", label: "Swiggy" },
    ]);

    const makeOrder = (id: number, name: string) => ({
      id,
      provider: "SWIGGY",
      status: "SIMULATED",
      total_paise: 15000,
      restaurant_id: `r-${id}`,
      restaurant_name: name,
      placed_at: "2026-12-06T12:00:00Z",
      items: [{ id: id * 10, item_id: "i1", name: "Dosa", quantity: 1, price_paise: 15000 }],
    });

    const fetchOrdersSpy = vi
      .spyOn(api, "fetchOrders")
      .mockResolvedValue({
        items: [makeOrder(100, "Initial Kitchen")],
        next_cursor: null,
        has_more: false,
      });

    let redirectHandler: ((orderRef: string | null) => void) | null = null;
    vi.spyOn(useVoiceSessionHook, "useVoiceSession").mockReturnValue({
      state: "listening",
      mode: "chat",
      sessionId: "s1",
      error: null,
      room: null,
      entries: [],
      isSending: false,
      isThinking: false,
      failedMessageId: null,
      chatError: null,
      connect: vi.fn().mockResolvedValue(undefined),
      disconnect: vi.fn(),
      switchMode: vi.fn().mockResolvedValue(undefined),
      sendMessage: vi.fn().mockResolvedValue(true),
      retryMessage: vi.fn().mockResolvedValue(true),
      cancelOrderRedirect: vi.fn(),
      registerOrderRedirectHandler: (fn) => {
        redirectHandler = fn;
        return () => {
          if (redirectHandler === fn) redirectHandler = null;
        };
      },
    });

    const checkoutPayload = {
      checkout_id: "chk-1",
      confirm_token: "tok-1",
      session_id: "s1",
      provider: "SWIGGY" as const,
      restaurant_id: "r-1",
      restaurant_name: "Order One Kitchen",
      summary_hash: "h1",
      summary_text: "Order One Kitchen summary",
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      changed_since_heard: false,
      items: [],
      subtotal_paise: 15000,
      delivery_fee_paise: 0,
      taxes_paise: 0,
      total_paise: 15000,
    };

    const checkoutState = {
      checkout: checkoutPayload,
      orderResult: {
        status: "placed" as const,
        message: "Practice order placed (sim-1).",
        order_ref: "sim-1",
        history_saved: true,
      },
      isSending: false,
      requestCheckout: vi.fn().mockResolvedValue(true),
      sendConfirm: vi.fn().mockResolvedValue(true),
      sendCancel: vi.fn().mockResolvedValue(true),
      removeItem: vi.fn().mockResolvedValue(true),
      clearCheckout: vi.fn(),
    };
    vi.spyOn(useCheckoutHook, "useCheckout").mockImplementation(() => checkoutState);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>,
    );

    // Wait for initial home orders cache to populate with order 100
    expect(await screen.findByText("Initial Kitchen")).toBeInTheDocument();

    // Navigate to /checkout and trigger first placed order redirect
    act(() => {
      window.history.pushState({}, "", "/checkout");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(await screen.findByText("Taking you back home.")).toBeInTheDocument();

    fetchOrdersSpy.mockResolvedValue({
      items: [makeOrder(101, "Order One Kitchen"), makeOrder(100, "Initial Kitchen")],
      next_cursor: null,
      has_more: false,
    });

    act(() => {
      redirectHandler?.("sim-1");
    });
    await queryClient.invalidateQueries({ queryKey: ["orders"] });

    // Redirect lands on Home ("/"), not "/history"
    expect(window.location.pathname).toBe("/");
    expect(screen.queryByText("Taking you back home.")).not.toBeInTheDocument();

    // Navigate to /history from Home -> new order 101 is highlighted once
    const viewAllAfterOrder1 = await screen.findByRole("link", { name: "View all" });
    await user.click(viewAllAfterOrder1);
    expect(await screen.findByRole("heading", { name: "Order history" })).toBeInTheDocument();
    const order1Btn = (await screen.findByText("Order One Kitchen")).closest("button")!;
    expect(order1Btn).toHaveClass("bg-tint", "border", "border-line-strong");

    // Navigate /history -> / -> /history again: highlight must NOT reappear
    await user.click(screen.getByRole("button", { name: "Back to home" }));
    const viewAllLink = await screen.findByRole("link", { name: "View all" });
    await user.click(viewAllLink);
    const order1AgainBtn = (await screen.findByText("Order One Kitchen")).closest("button")!;
    expect(order1AgainBtn).not.toHaveClass("border-line-strong");

    // Second placed order in the same session: redirects to /, then visiting /profile -> /history
    // still highlights its own new row (order 102) and NOT order 101
    act(() => {
      window.history.pushState({}, "", "/checkout");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    fetchOrdersSpy.mockResolvedValue({
      items: [
        makeOrder(102, "Order Two Kitchen"),
        makeOrder(101, "Order One Kitchen"),
        makeOrder(100, "Initial Kitchen"),
      ],
      next_cursor: null,
      has_more: false,
    });

    act(() => {
      redirectHandler?.("sim-2");
    });
    await queryClient.invalidateQueries({ queryKey: ["orders"] });

    expect(window.location.pathname).toBe("/");
    // Visit /profile before /history: highlight must stay preserved
    act(() => {
      window.history.pushState({}, "", "/profile");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    act(() => {
      window.history.pushState({}, "", "/history");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });

    const order2Btn = (await screen.findByText("Order Two Kitchen")).closest("button")!;
    expect(order2Btn).toHaveClass("bg-tint", "border", "border-line-strong");
    expect(screen.getByText("Order One Kitchen").closest("button")!).not.toHaveClass(
      "border-line-strong",
    );
  });

  it("gives no highlight and no crash when orders cache was never loaded", async () => {
    window.history.pushState({}, "", "/checkout");

    vi.spyOn(api, "fetchCurrentUser").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
    });
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "42",
      email: "user@example.com",
      name: "Abiney",
      phone: null,
    });
    vi.spyOn(api, "fetchOperators").mockResolvedValue([
      { provider: "SWIGGY", connected: true, mode: "mock", label: "Swiggy" },
    ]);
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [
        {
          id: 500,
          provider: "SWIGGY",
          status: "SIMULATED",
          total_paise: 12000,
          restaurant_id: "r-500",
          restaurant_name: "Never Cached Kitchen",
          placed_at: "2026-12-06T12:00:00Z",
          items: [{ id: 1, item_id: "i1", name: "Idli", quantity: 2, price_paise: 6000 }],
        },
      ],
      next_cursor: null,
      has_more: false,
    });

    let redirectHandler: ((orderRef: string | null) => void) | null = null;
    vi.spyOn(useVoiceSessionHook, "useVoiceSession").mockReturnValue({
      state: "listening",
      mode: "chat",
      sessionId: "s1",
      error: null,
      room: null,
      entries: [],
      isSending: false,
      isThinking: false,
      failedMessageId: null,
      chatError: null,
      connect: vi.fn().mockResolvedValue(undefined),
      disconnect: vi.fn(),
      switchMode: vi.fn().mockResolvedValue(undefined),
      sendMessage: vi.fn().mockResolvedValue(true),
      retryMessage: vi.fn().mockResolvedValue(true),
      cancelOrderRedirect: vi.fn(),
      registerOrderRedirectHandler: (fn) => {
        redirectHandler = fn;
        return () => {
          if (redirectHandler === fn) redirectHandler = null;
        };
      },
    });
    vi.spyOn(useCheckoutHook, "useCheckout").mockReturnValue({
      checkout: null,
      orderResult: {
        status: "placed",
        message: "Practice order placed (sim-99).",
        order_ref: "sim-99",
        history_saved: true,
      },
      isSending: false,
      requestCheckout: vi.fn().mockResolvedValue(true),
      sendConfirm: vi.fn().mockResolvedValue(true),
      sendCancel: vi.fn().mockResolvedValue(true),
      removeItem: vi.fn().mockResolvedValue(true),
      clearCheckout: vi.fn(),
    });

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Taking you back home.")).toBeInTheDocument();
    act(() => {
      redirectHandler?.("sim-99");
    });

    const rowBtn = (await screen.findByText("Never Cached Kitchen")).closest("button")!;
    expect(rowBtn).not.toHaveClass("border-line-strong");
  });
});
