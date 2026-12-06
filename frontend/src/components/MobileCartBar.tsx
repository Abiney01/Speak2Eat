import { useState } from "react";
import { paiseToRupees, type CartState } from "../hooks/useCart";
import { CartPanel } from "./CartPanel";
import { OrderHistoryList } from "./OrderHistoryList";
import { Money, Sheet } from "./ui";

export interface MobileCartBarProps {
  cart: CartState | null;
  onCheckout?: () => void;
}

type SheetTab = "cart" | "history";

export function MobileCartBar({ cart, onCheckout }: MobileCartBarProps) {
  const [open, setOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<SheetTab>("cart");

  const items = cart?.items ?? [];
  const totalQty = items.reduce((sum, item) => sum + item.qty, 0);
  const hasItems = items.length > 0;
  const totalRupees = cart ? paiseToRupees(cart.total) : 0;
  const countLabel = `${totalQty} ${totalQty === 1 ? "item" : "items"}`;

  const handleOpen = () => {
    setActiveTab("cart");
    setOpen(true);
  };

  return (
    <>
      <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-surface px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] md:hidden">
        <button
          type="button"
          onClick={handleOpen}
          className={[
            "flex min-h-12 w-full items-center justify-between gap-3 rounded-pill px-5 py-2.5 text-base font-semibold transition-opacity duration-150 ease-out cursor-pointer",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
            hasItems
              ? "bg-go text-go-ink hover:opacity-90"
              : "border border-line bg-bg text-ink hover:bg-surface",
          ].join(" ")}
        >
          <span className="tabular-nums">
            {countLabel} · <Money amount={totalRupees} /> ·{" "}
            {hasItems ? "Checkout" : "Cart"}
          </span>
          <span className="text-sm font-medium">Open</span>
        </button>
      </div>

      <Sheet
        open={open}
        onClose={() => setOpen(false)}
        title="Cart and history"
      >
        <div className="flex flex-col gap-4">
          <div
            role="tablist"
            aria-label="Cart and history"
            className="grid grid-cols-2 gap-1 rounded-pill border border-line bg-bg p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "cart"}
              onClick={() => setActiveTab("cart")}
              className={[
                "min-h-11 rounded-pill px-4 text-sm font-medium transition-colors duration-150 ease-out cursor-pointer",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
                activeTab === "cart"
                  ? "bg-ink text-bg"
                  : "text-ink-soft hover:text-ink",
              ].join(" ")}
            >
              Cart
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "history"}
              onClick={() => setActiveTab("history")}
              className={[
                "min-h-11 rounded-pill px-4 text-sm font-medium transition-colors duration-150 ease-out cursor-pointer",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
                activeTab === "history"
                  ? "bg-ink text-bg"
                  : "text-ink-soft hover:text-ink",
              ].join(" ")}
            >
              History
            </button>
          </div>

          <div role="tabpanel">
            {activeTab === "cart" ? (
              <CartPanel
                cart={cart}
                onCheckout={() => {
                  setOpen(false);
                  if (onCheckout) {
                    onCheckout();
                  } else {
                    window.history.pushState({}, "", "/checkout");
                    window.dispatchEvent(new PopStateEvent("popstate"));
                  }
                }}
              />
            ) : (
              <OrderHistoryList />
            )}
          </div>
        </div>
      </Sheet>
    </>
  );
}
