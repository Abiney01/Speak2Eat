import { useState } from "react";
import { type CartState } from "../hooks/useCart";
import { paiseToRupees } from "../utils/format";
import { CartPanel } from "./CartPanel";
import { OrderHistoryList } from "./OrderHistoryList";
import { Badge, Money, Sheet, Tabs } from "./ui";

interface MobileCartBarProps {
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
      <div className="fixed inset-x-0 bottom-0 z-[var(--z-bar)] border-t border-line bg-surface px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] md:hidden">
        <button
          type="button"
          onClick={handleOpen}
          className={[
            "flex min-h-12 w-full items-center justify-between gap-3 rounded-pill px-5 py-2.5 text-base font-semibold transition-opacity duration-(--dur-fast) ease-out motion-reduce:transition-none cursor-pointer",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
            hasItems
              ? "bg-go text-go-ink hover:opacity-90"
              : "border border-line bg-bg text-ink hover:bg-surface",
          ].join(" ")}
        >
          <span className="tabular-nums">
            {hasItems ? (
              <>
                {countLabel} · <Money amount={totalRupees} /> · Review order
              </>
            ) : (
              "Cart"
            )}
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
          <Tabs
            aria-label="Cart and history"
            fullWidth
            value={activeTab}
            onValueChange={(id) => setActiveTab(id as SheetTab)}
            items={[
              {
                id: "cart",
                label: "Cart",
                badge: hasItems ? (
                  <Badge variant="tint">{totalQty}</Badge>
                ) : undefined,
              },
              { id: "history", label: "History" },
            ]}
          />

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
