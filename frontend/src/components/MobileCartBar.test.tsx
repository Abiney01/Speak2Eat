import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { CartState } from "../hooks/useCart";
import { MobileCartBar } from "./MobileCartBar";

const SAMPLE_CART: CartState = {
  version: 1,
  provider: "mock",
  items: [{ id: "dosa-masala", name: "Masala Dosa", qty: 2, price: 24000 }],
  subtotal: 48000,
  fees: 0,
  total: 48000,
  summary_hash: "h1",
  changed_since_heard: false,
};

function renderMobileCartBar(cart: CartState | null) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MobileCartBar cart={cart} />
    </QueryClientProvider>,
  );
}

describe("MobileCartBar", () => {
  it("shows summary bar and switches between Cart and History tabs in Sheet", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchOrders").mockResolvedValue({
      items: [],
      total: 0,
      limit: 10,
      offset: 0,
    });

    renderMobileCartBar(SAMPLE_CART);

    const barButton = screen.getByRole("button", { name: /2 items/i });
    expect(barButton).toHaveTextContent("₹480");
    expect(barButton).toHaveTextContent("2 items · ₹480 · Review order");

    await user.click(barButton);
    expect(
      screen.getByRole("dialog", { name: "Cart and history" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Masala Dosa")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "History" }));
    expect(await screen.findByText("No orders yet")).toBeInTheDocument();
  });

  it("shows Cart when empty", () => {
    renderMobileCartBar(null);
    const barButton = screen.getByRole("button", { name: /Cart/i });
    expect(barButton).toHaveTextContent("Cart");
  });
});
