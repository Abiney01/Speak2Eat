import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import * as useAgentStatusHook from "../hooks/useAgentStatus";
import type { CartState } from "../hooks/useCart";
import type { CheckoutPayload } from "../hooks/useCheckout";
import { CheckoutPage } from "./CheckoutPage";

const CART: CartState = {
  version: 1,
  provider: "mock",
  items: [{ id: "dosa-masala", name: "Masala Dosa", qty: 2, price: 14000 }],
  subtotal: 28000,
  fees: 3000,
  total: 31000,
  summary_hash: "hash-1",
  changed_since_heard: false,
};

const CHECKOUT: CheckoutPayload = {
  confirm_token: "tok-123",
  session_id: "sess-1",
  expires_at: Date.now() + 120_000,
  summary_hash: "hash-1",
  summary_text: "Your cart has 2 Masala Dosa, total rupees 310.",
};

function renderCheckout(
  overrides: Partial<React.ComponentProps<typeof CheckoutPage>> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <CheckoutPage
        cart={CART}
        checkout={CHECKOUT}
        orderResult={null}
        isSending={false}
        onConfirm={vi.fn().mockResolvedValue(true)}
        onCancel={vi.fn().mockResolvedValue(true)}
        onBackToVoice={vi.fn()}
        onViewOrdersNow={vi.fn()}
        {...overrides}
      />
    </QueryClientProvider>,
  );
}

describe("CheckoutPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, "fetchOperators").mockResolvedValue([
      { provider: "SWIGGY", connected: true, mode: "mock", label: "Swiggy" },
    ]);
    vi.spyOn(api, "fetchAddresses").mockResolvedValue([
      {
        id: 1,
        label: "Home",
        line1: "12 MG Road",
        line2: null,
        city: "Bengaluru",
        pincode: "560038",
        is_default: true,
        created_at: "2026-12-01T10:00:00Z",
      },
    ]);
  });

  it("renders summary, address, 56px Confirm button, and calls onConfirm", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn().mockResolvedValue(true);
    renderCheckout({ onConfirm });

    expect(await screen.findByText(/12 MG Road/)).toBeInTheDocument();
    expect(screen.getByText("Masala Dosa")).toBeInTheDocument();
    expect(screen.getByText("₹310")).toBeInTheDocument();
    expect(screen.getByText(/Confirm within/)).toBeInTheDocument();

    const confirmBtn = screen.getByRole("button", { name: /Confirm order/ });
    expect(confirmBtn).toBeEnabled();
    await user.click(confirmBtn);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("disables Confirm when changed_since_heard or summary_hash mismatches", () => {
    renderCheckout({
      cart: { ...CART, summary_hash: "different-hash" },
    });

    expect(
      screen.getByRole("button", { name: /Confirm order/ }),
    ).toBeDisabled();
    const alerts = screen.getAllByRole("alert");
    expect(
      alerts.some((el) =>
        el.textContent?.includes("Your cart changed since I last read it out."),
      ),
    ).toBe(true);
  });

  it("disables Confirm and Cancel when expired", () => {
    renderCheckout({
      checkout: { ...CHECKOUT, expires_at: Date.now() - 1000 },
    });

    expect(
      screen.getByRole("button", { name: /Confirm order/ }),
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(screen.getByText("Confirmation expired")).toBeInTheDocument();
  });

  it("redirects back to voice when cart or checkout is missing", () => {
    const onBackToVoice = vi.fn();
    renderCheckout({ checkout: null, onBackToVoice });
    expect(onBackToVoice).toHaveBeenCalledTimes(1);
  });

  it("shows practice mode result and placed order reference result", () => {
    const { rerender } = renderCheckout({
      orderResult: {
        status: "ordering_disabled",
        message: "Ordering is disabled in this environment.",
        order_ref: null,
      },
    });
    expect(
      screen.getByText("Practice mode: nothing was ordered."),
    ).toBeInTheDocument();

    rerender(
      <QueryClientProvider
        client={
          new QueryClient({
            defaultOptions: { queries: { retry: false } },
          })
        }
      >
        <CheckoutPage
          cart={CART}
          checkout={CHECKOUT}
          orderResult={{
            status: "placed",
            message: "Order placed",
            order_ref: "SWG-9988",
            history_saved: true,
          }}
          isSending={false}
          onConfirm={vi.fn().mockResolvedValue(true)}
          onCancel={vi.fn().mockResolvedValue(true)}
          onBackToVoice={vi.fn()}
          onViewOrdersNow={vi.fn()}
        />
      </QueryClientProvider>,
    );
    expect(
      screen.getByText("Practice order placed"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Order reference: SWG-9988. Saved to your history."),
    ).toBeInTheDocument();

    rerender(
      <QueryClientProvider
        client={
          new QueryClient({
            defaultOptions: { queries: { retry: false } },
          })
        }
      >
        <CheckoutPage
          cart={CART}
          checkout={CHECKOUT}
          orderResult={{
            status: "timeout",
            message: "Order placement timed out.",
            order_ref: null,
          }}
          isSending={false}
          onConfirm={vi.fn().mockResolvedValue(true)}
          onCancel={vi.fn().mockResolvedValue(true)}
          onBackToVoice={vi.fn()}
          onViewOrdersNow={vi.fn()}
        />
      </QueryClientProvider>,
    );
    expect(screen.getByText("Order timed out")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("keeps placed banner visible with Back to voice when cart and checkout are cleared", async () => {
    const user = userEvent.setup();
    const onBackToVoice = vi.fn();
    renderCheckout({
      cart: { ...CART, items: [], subtotal: 0, fees: 0, total: 0 },
      checkout: null,
      orderResult: {
        status: "placed",
        message: "Practice order placed (sim-0001).",
        order_ref: "sim-0001",
        history_saved: true,
      },
      onBackToVoice,
    });

    expect(onBackToVoice).not.toHaveBeenCalled();
    expect(screen.getByText("Practice order placed")).toBeInTheDocument();
    expect(
      screen.getByText("Order reference: sim-0001. Saved to your history."),
    ).toBeInTheDocument();

    const backButtons = screen.getAllByRole("button", { name: /Back to voice/i });
    expect(backButtons.length).toBeGreaterThanOrEqual(1);
    await user.click(backButtons[backButtons.length - 1]);
    expect(onBackToVoice).toHaveBeenCalledTimes(1);
  });

  it("renders historyStatusLine cleanly for true, false, and unknown history_saved", () => {
    const { rerender } = renderCheckout({
      orderResult: {
        status: "placed",
        message: "Practice order placed (sim-1).",
        order_ref: "sim-1",
        history_saved: true,
      },
    });
    expect(screen.getByText("Order reference: sim-1. Saved to your history.")).toBeInTheDocument();

    rerender(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <CheckoutPage
          cart={CART}
          checkout={CHECKOUT}
          orderResult={{
            status: "placed",
            message: "Practice order placed (sim-2).",
            order_ref: "sim-2",
            history_saved: false,
          }}
          isSending={false}
          onConfirm={vi.fn().mockResolvedValue(true)}
          onCancel={vi.fn().mockResolvedValue(true)}
          onBackToVoice={vi.fn()}
          onViewOrdersNow={vi.fn()}
        />
      </QueryClientProvider>,
    );
    expect(
      screen.getByText("Order reference: sim-2. Could not be saved to your history."),
    ).toBeInTheDocument();

    rerender(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <CheckoutPage
          cart={CART}
          checkout={CHECKOUT}
          orderResult={{
            status: "placed",
            message: "Practice order placed (sim-3).",
            order_ref: "sim-3",
          }}
          isSending={false}
          onConfirm={vi.fn().mockResolvedValue(true)}
          onCancel={vi.fn().mockResolvedValue(true)}
          onBackToVoice={vi.fn()}
          onViewOrdersNow={vi.fn()}
        />
      </QueryClientProvider>,
    );
    expect(screen.getByText("Order reference: sim-3.")).toBeInTheDocument();
  });

  it("renders placed banner with Taking you back home, Go home now (go/lg), and no countdown animation", async () => {
    const user = userEvent.setup();
    const onViewOrdersNow = vi.fn();
    renderCheckout({
      cart: null,
      checkout: null,
      orderResult: {
        status: "placed",
        message: "Practice order placed (sim-9).",
        order_ref: "sim-9",
        history_saved: true,
      },
      onViewOrdersNow,
    });

    expect(screen.getByText("Practice order placed")).toBeInTheDocument();
    expect(screen.getByText("Taking you back home.")).toBeInTheDocument();

    const goHomeBtn = screen.getByRole("button", { name: "Go home now" });
    expect(goHomeBtn).toHaveClass("bg-go", "min-h-14");
    expect(goHomeBtn.closest("[role='status']")?.innerHTML ?? "").not.toMatch(/animate-/);

    await user.click(goHomeBtn);
    expect(onViewOrdersNow).toHaveBeenCalledTimes(1);
  });

  it("renders Order confirmed in live mode and keeps Try again for failed, rejected, timeout, and ordering_disabled", async () => {
    vi.spyOn(useAgentStatusHook, "useAgentStatus").mockReturnValue({
      orderingMode: "live",
      agentState: "listening",
      scenario: null,
      message: null,
    });

    const { rerender } = renderCheckout({
      cart: null,
      checkout: null,
      orderResult: {
        status: "placed",
        message: "Order confirmed (live-1).",
        order_ref: "live-1",
        history_saved: false,
      },
    });

    expect(await screen.findByText("Order confirmed")).toBeInTheDocument();
    expect(
      screen.getByText("Order reference: live-1. Could not be saved to your history."),
    ).toBeInTheDocument();
    expect(screen.getByText("Taking you back home.")).toBeInTheDocument();

    for (const status of ["failed", "rejected", "timeout", "ordering_disabled"] as const) {
      rerender(
        <QueryClientProvider
          client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
        >
          <CheckoutPage
            cart={CART}
            checkout={CHECKOUT}
            orderResult={{
              status,
              message: `Status ${status}.`,
              order_ref: null,
            }}
            isSending={false}
            onConfirm={vi.fn().mockResolvedValue(true)}
            onCancel={vi.fn().mockResolvedValue(true)}
            onBackToVoice={vi.fn()}
            onViewOrdersNow={vi.fn()}
          />
        </QueryClientProvider>,
      );
      expect(screen.queryByText("Taking you back home.")).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Go home now" })).not.toBeInTheDocument();
    }
  });

  it("shows conflicting item, reason, and Remove button in checkout-only mode", async () => {
    const onRemoveItem = vi.fn().mockResolvedValue(true);
    renderCheckout({
      isCheckoutOnly: true,
      onRemoveItem,
      orderResult: {
        status: "rejected",
        message: "Cannot place order due to cart conflicts.",
        order_ref: null,
        conflicts: [
          {
            item_id: "che_04",
            name: "Chicken Chettinad",
            reason: "conflicts with your veg diet",
          },
        ],
      },
    });

    expect(await screen.findByText("Chicken Chettinad")).toBeInTheDocument();
    expect(screen.getByText(/conflicts with your veg diet/)).toBeInTheDocument();
    const removeBtn = screen.getByRole("button", {
      name: "Remove Chicken Chettinad",
    });
    removeBtn.click();
    expect(onRemoveItem).toHaveBeenCalledWith("che_04");
  });
});
