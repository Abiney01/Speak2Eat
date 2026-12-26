import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { CartState } from "../hooks/useCart";
import { PREFERENCES_QUERY_KEY } from "../hooks/useTasteProfile";
import { CartPanel } from "./CartPanel";

function renderWithQuery(ui: ReactNode, budgetMaxPaise: number | null = null) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  client.setQueryData(PREFERENCES_QUERY_KEY, {
    user_id: 1,
    cuisines: [],
    spice_level: null,
    diet: null,
    allergies: [],
    budget_min_paise: null,
    budget_max_paise: budgetMaxPaise,
    dislikes: [],
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
  );
}

const SAMPLE_CART: CartState = {
  version: 1,
  provider: "mock",
  items: [
    { id: "dosa-masala", name: "Masala Dosa", qty: 2, price: 14000 },
    { id: "coffee-filter", name: "Filter Coffee", qty: 1, price: 6000 },
  ],
  subtotal: 34000,
  fees: 3000,
  total: 37000,
  summary_hash: "hash-1",
  changed_since_heard: false,
};

describe("CartPanel", () => {
  it("renders empty state and disables Review order when cart is empty", () => {
    renderWithQuery(<CartPanel cart={null} />);

    expect(screen.getByText("Your cart")).toBeInTheDocument();
    expect(screen.getByText("0 items")).toBeInTheDocument();
    expect(
      screen.getByText("Your cart is empty. Say what you'd like."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Add items to review your order."),
    ).toBeInTheDocument();
    const reviewBtn = screen.getByRole("button", { name: "Review order from cart" });
    expect(reviewBtn).toHaveTextContent("Review order");
    expect(reviewBtn).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Order history" })).not.toBeInTheDocument();
  });

  it("renders read-only items, totals via Money, and navigates to /checkout", async () => {
    const user = userEvent.setup();
    const pushSpy = vi.spyOn(window.history, "pushState");

    renderWithQuery(<CartPanel cart={SAMPLE_CART} />);

    expect(screen.getByText("3 items")).toBeInTheDocument();
    expect(screen.getByText("Masala Dosa")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("₹280")).toBeInTheDocument();
    expect(screen.getByText("Filter Coffee")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByText("₹60")).toBeInTheDocument();
    expect(screen.getByText("₹340")).toBeInTheDocument();
    expect(screen.getByText("₹30")).toBeInTheDocument();
    expect(screen.getByText("₹370")).toBeInTheDocument();

    const reviewBtn = screen.getByRole("button", { name: "Review order from cart" });
    expect(reviewBtn).toHaveTextContent("Review order");
    expect(reviewBtn).toBeEnabled();
    await user.click(reviewBtn);

    expect(pushSpy).toHaveBeenCalledWith({}, "", "/checkout");
    pushSpy.mockRestore();
  });

  it("renders singular item count for a one-item cart", () => {
    renderWithQuery(
      <CartPanel
        cart={{
          ...SAMPLE_CART,
          items: [{ id: "dosa-masala", name: "Masala Dosa", qty: 1, price: 14000 }],
          subtotal: 14000,
          fees: 3000,
          total: 17000,
        }}
      />,
    );

    expect(screen.getByText("1 item")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByText("₹170")).toBeInTheDocument();
  });

  it("shows CartChangedAlert when changed_since_heard is true", () => {
    renderWithQuery(
      <CartPanel cart={{ ...SAMPLE_CART, changed_since_heard: true }} />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Your cart changed since I last read it out. Listen again, then confirm.",
    );
  });

  it("shows over-budget warning while over max budget and hides it when within budget without disabling review", () => {
    const overCart: CartState = {
      ...SAMPLE_CART,
      subtotal: 42000,
      fees: 3000,
      total: 45000,
    };
    const { unmount } = renderWithQuery(<CartPanel cart={overCart} />, 40000);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Over your budget of ₹400 by ₹50.",
    );
    expect(
      screen.getByRole("button", { name: "Review order from cart" }),
    ).toBeEnabled();
    unmount();

    // Back within budget -> no warning banner
    renderWithQuery(<CartPanel cart={SAMPLE_CART} />, 40000);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
