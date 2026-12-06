import {
  formatInr,
  paiseToRupees,
  type CartItem,
  type CartState,
} from "../hooks/useCart";
import { Banner, Button, EmptyState, Money, Panel } from "./ui";

function CartLine({ item }: { item: CartItem }) {
  const linePaise = item.price * item.qty;
  return (
    <li className="flex items-baseline justify-between gap-3 py-2 text-base">
      <div className="min-w-0 flex-1">
        <span className="font-medium text-ink">{item.name}</span>
        <span className="ml-2 text-sm text-ink-soft tabular-nums">
          ×{item.qty}
        </span>
      </div>
      <Money
        amount={paiseToRupees(linePaise)}
        className="shrink-0 font-medium text-ink"
      />
    </li>
  );
}

function CartTotals({
  subtotal,
  fees,
  total,
}: {
  subtotal: number;
  fees: number;
  total: number;
}) {
  return (
    <dl className="space-y-1.5 border-t border-line pt-3 text-sm">
      <div className="flex items-center justify-between text-ink-soft">
        <dt>Subtotal</dt>
        <dd>
          <Money amount={paiseToRupees(subtotal)} />
        </dd>
      </div>
      <div className="flex items-center justify-between text-ink-soft">
        <dt>Delivery &amp; fees</dt>
        <dd>
          <Money amount={paiseToRupees(fees)} />
        </dd>
      </div>
      <div className="flex items-center justify-between pt-1 text-base font-semibold text-ink">
        <dt>Total</dt>
        <dd>
          <Money amount={paiseToRupees(total)} />
        </dd>
      </div>
    </dl>
  );
}

function CartChangedAlert() {
  return (
    <Banner variant="alert">
      Your cart changed since I last read it out. Listen again, then confirm.
    </Banner>
  );
}

interface CartPanelProps {
  cart: CartState | null;
  onCheckout?: () => void;
  onHistory?: () => void;
  className?: string;
}

function navigateToCheckout() {
  window.history.pushState({}, "", "/checkout");
  window.dispatchEvent(new PopStateEvent("popstate"));
}

function navigateToHistory() {
  window.history.pushState({}, "", "/history");
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function CartPanel({ cart, onCheckout, onHistory, className }: CartPanelProps) {
  const items = cart?.items ?? [];
  const hasItems = items.length > 0;
  const totalQty = items.reduce((sum, item) => sum + item.qty, 0);
  const countLabel = `${totalQty} ${totalQty === 1 ? "item" : "items"}`;

  const liveAnnouncement = hasItems && cart
    ? `Your cart has ${countLabel}, total ${formatInr(paiseToRupees(cart.total))}.`
    : "Your cart is empty.";

  const handleCheckout = () => {
    if (!hasItems) return;
    if (onCheckout) {
      onCheckout();
    } else {
      navigateToCheckout();
    }
  };

  return (
    <Panel className={["flex flex-col gap-4", className].filter(Boolean).join(" ")}>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-xl font-semibold text-ink">Your cart</h2>
        <span className="text-sm font-medium text-ink-soft tabular-nums">
          {countLabel}
        </span>
      </div>

      <p className="sr-only" aria-live="polite">
        {liveAnnouncement}
      </p>

      {cart?.changed_since_heard && <CartChangedAlert />}

      {!hasItems ? (
        <EmptyState title="Your cart is empty. Say what you'd like." />
      ) : (
        <>
          <ul className="divide-y divide-line">
            {items.map((item) => (
              <CartLine key={item.id} item={item} />
            ))}
          </ul>

          {cart && (
            <CartTotals
              subtotal={cart.subtotal}
              fees={cart.fees}
              total={cart.total}
            />
          )}
        </>
      )}

      <div className="flex flex-col gap-2 pt-1">
        {!hasItems && (
          <p className="text-sm text-ink-soft">
            Add items by voice to check out.
          </p>
        )}
        <Button
          variant="go"
          size="lg"
          disabled={!hasItems}
          onClick={handleCheckout}
          className="w-full"
        >
          Checkout
        </Button>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => (onHistory ? onHistory() : navigateToHistory())}
          className="min-h-11 w-full"
        >
          Order history
        </Button>
      </div>
    </Panel>
  );
}
