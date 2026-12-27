import { type CartItem, type CartState } from "../hooks/useCart";
import { usePreferences } from "../hooks/useTasteProfile";
import { formatInr, paiseToRupees } from "../utils/format";
import {
  Badge,
  Banner,
  Button,
  CartIcon,
  EmptyState,
  Icon,
  Money,
  Panel,
  PriceRow,
  QtyStepper,
} from "./ui";

function CartLine({ item }: { item: CartItem }) {
  const linePaise = item.price * item.qty;
  return (
    <li className="flex items-center justify-between gap-3 py-2.5 text-base">
      <span className="min-w-0 flex-1 font-medium text-ink">{item.name}</span>
      <QtyStepper qty={item.qty} itemName={item.name} />
      <Money
        amount={paiseToRupees(linePaise)}
        className="min-w-14 shrink-0 text-right font-medium text-ink"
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
    <div className="space-y-1.5 border-t border-line pt-3">
      <PriceRow label="Subtotal" amount={paiseToRupees(subtotal)} />
      <PriceRow label="Delivery & fees" amount={paiseToRupees(fees)} />
      <PriceRow
        label="Total"
        amount={paiseToRupees(total)}
        emphasis
        className="pt-1"
      />
    </div>
  );
}

function CartChangedAlert() {
  return (
    <Banner variant="alert">
      Your cart changed since I last read it out. Listen again, then confirm.
    </Banner>
  );
}

function OverBudgetAlert({
  totalPaise,
  maxBudgetPaise,
}: {
  totalPaise: number;
  maxBudgetPaise: number;
}) {
  const overPaise = totalPaise - maxBudgetPaise;
  return (
    <Banner variant="alert">
      Over your budget of {formatInr(paiseToRupees(maxBudgetPaise))} by{" "}
      {formatInr(paiseToRupees(overPaise))}. You can still review and order.
    </Banner>
  );
}

interface CartPanelProps {
  cart: CartState | null;
  onCheckout?: () => void;
  className?: string;
}

function navigateToCheckout() {
  window.history.pushState({}, "", "/checkout");
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function CartPanel({ cart, onCheckout, className }: CartPanelProps) {
  const { data: preferences } = usePreferences();
  const items = cart?.items ?? [];
  const hasItems = items.length > 0;
  const totalQty = items.reduce((sum, item) => sum + item.qty, 0);
  const countLabel = `${totalQty} ${totalQty === 1 ? "item" : "items"}`;
  const maxBudgetPaise = preferences?.budget_max_paise ?? null;
  const isOverBudget = Boolean(
    hasItems &&
      cart &&
      typeof maxBudgetPaise === "number" &&
      maxBudgetPaise > 0 &&
      cart.total > maxBudgetPaise,
  );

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
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Icon size="md" className="text-ink-soft">
            <CartIcon />
          </Icon>
          <h2 className="text-xl font-semibold text-ink">Your cart</h2>
        </div>
        <Badge variant="tint">{countLabel}</Badge>
      </div>

      <p className="sr-only" aria-live="polite">
        {liveAnnouncement}
      </p>

      {cart?.changed_since_heard && <CartChangedAlert />}

      {isOverBudget && cart && typeof maxBudgetPaise === "number" && (
        <OverBudgetAlert totalPaise={cart.total} maxBudgetPaise={maxBudgetPaise} />
      )}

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
            Add items to review your order.
          </p>
        )}
        <Button
          variant="go"
          size="lg"
          disabled={!hasItems}
          onClick={handleCheckout}
          aria-label="Review order from cart"
          className="w-full"
        >
          Review order
        </Button>
      </div>
    </Panel>
  );
}
