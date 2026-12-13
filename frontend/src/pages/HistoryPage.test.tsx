import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import * as api from "../api";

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
});
