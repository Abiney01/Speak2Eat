import { useEffect, useState } from "react";
import type { DeliveryAddress } from "../api";
import { AddressSheet } from "../components/AddressSheet";
import { PracticeBanner } from "../components/PracticeBanner";
import {
  Badge,
  Banner,
  BoltIcon,
  Button,
  CardIcon,
  ClockIcon,
  Icon,
  MapPinOutlineIcon,
  Money,
  PageHeader,
  Panel,
  PriceRow,
} from "../components/ui";
import { type CartState } from "../hooks/useCart";
import { formatInr, paiseToRupees } from "../utils/format";
import { useAgentStatus } from "../hooks/useAgentStatus";
import type { CheckoutPayload, OrderResultPayload } from "../hooks/useCheckout";
import { useOperator } from "../hooks/useOperators";
import { useAddresses } from "../hooks/useProfile";
import { usePreferences } from "../hooks/useTasteProfile";

const ORDER_SAVED_LINE = "Saved to your history.";
const ORDER_NOT_SAVED_LINE = "Could not be saved to your history.";
const ORDER_REF_ONLY_LINE = "";

function historyStatusLine(orderResult: OrderResultPayload): string {
  const refPrefix = orderResult.order_ref
    ? `Order reference: ${orderResult.order_ref}.`
    : orderResult.message;
  if (orderResult.history_saved === true) {
    return `${refPrefix} ${ORDER_SAVED_LINE}`;
  }
  if (orderResult.history_saved === false) {
    return `${refPrefix} ${ORDER_NOT_SAVED_LINE}`;
  }
  return ORDER_REF_ONLY_LINE ? `${refPrefix} ${ORDER_REF_ONLY_LINE}` : refPrefix;
}

function formatCountdown(remainingMs: number): string {
  const totalSeconds = Math.max(0, Math.ceil(remainingMs / 1000));
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function ExpiryPill({
  isExpired,
  remainingMs,
}: {
  isExpired: boolean;
  remainingMs: number;
}) {
  return (
    <span
      className={[
        "inline-flex min-h-9 items-center gap-1.5 rounded-pill border px-3 text-sm font-medium tabular-nums",
        isExpired
          ? "border-alert bg-alert-soft text-alert"
          : "border-line bg-surface text-ink",
      ].join(" ")}
    >
      <Icon size="sm">
        <ClockIcon />
      </Icon>
      <span>
        {isExpired
          ? "Confirmation expired"
          : `Confirm within ${formatCountdown(remainingMs)}`}
      </span>
    </span>
  );
}

function OrderSummaryPanel({ cart }: { cart: CartState }) {
  const totalQty = cart.items.reduce((sum, item) => sum + item.qty, 0);
  const countLabel = `${totalQty} ${totalQty === 1 ? "item" : "items"}`;

  return (
    <Panel className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-xl font-semibold text-ink">Order summary</h2>
        <Badge variant="tint">{countLabel}</Badge>
      </div>

      <ul className="divide-y divide-line">
        {cart.items.map((item) => (
          <li
            key={item.id}
            className="flex items-baseline justify-between gap-3 py-2.5 text-base"
          >
            <div className="min-w-0 flex-1">
              <span className="font-medium text-ink">{item.name}</span>
              <span className="ml-2 text-sm text-ink-soft tabular-nums">
                ×{item.qty}
              </span>
            </div>
            <Money
              amount={paiseToRupees(item.price * item.qty)}
              className="shrink-0 font-medium text-ink"
            />
          </li>
        ))}
      </ul>

      <div className="space-y-2 border-t border-line pt-3">
        <PriceRow label="Subtotal" amount={paiseToRupees(cart.subtotal)} />
        <PriceRow label="Delivery" amount={paiseToRupees(cart.fees)} />
        <div className="rounded-field bg-tint/60 px-3 py-2">
          <PriceRow
            label="Total to pay"
            amount={paiseToRupees(cart.total)}
            emphasis
          />
        </div>
      </div>
    </Panel>
  );
}

function DeliverToPanel({
  address,
  onChangeClick,
}: {
  address: DeliveryAddress | null;
  onChangeClick: () => void;
}) {
  const addressText = address
    ? [address.line1, address.line2, address.city, address.pincode]
        .filter(Boolean)
        .join(", ")
    : "No default delivery address saved.";

  return (
    <Panel className="flex flex-col gap-2.5">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Icon size="sm" className="text-ink-soft">
            <MapPinOutlineIcon />
          </Icon>
          <h2 className="text-base font-semibold text-ink">Deliver to</h2>
        </div>

        <button
          type="button"
          onClick={onChangeClick}
          className="inline-flex min-h-11 cursor-pointer items-center rounded-field px-2 text-sm font-medium text-ink underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
        >
          Change
        </button>
      </div>

      <div className="flex flex-col gap-1 text-sm">
        {address?.label && (
          <span className="font-semibold text-ink">{address.label}</span>
        )}
        <p className="text-ink-soft">{addressText}</p>
      </div>
    </Panel>
  );
}

function PaymentPanel({ method }: { method: string }) {
  const [showChangeInfo, setShowChangeInfo] = useState(false);
  const isUpi = method.trim().toUpperCase() === "UPI";

  return (
    <Panel className="flex flex-col gap-2.5">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Icon size="sm" className="text-ink-soft">
            <CardIcon />
          </Icon>
          <h2 className="text-base font-semibold text-ink">Payment</h2>
        </div>

        <button
          type="button"
          onClick={() => setShowChangeInfo((prev) => !prev)}
          className="inline-flex min-h-11 cursor-pointer items-center rounded-field px-2 text-sm font-medium text-ink underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
        >
          Change
        </button>
      </div>

      <div className="flex items-center gap-2 text-sm font-medium text-ink">
        {isUpi && (
          <Icon size="sm" className="text-ink">
            <BoltIcon />
          </Icon>
        )}
        <span>{method}</span>
      </div>

      {showChangeInfo && (
        <Banner variant="info">
          Changing payment method is not available yet.
        </Banner>
      )}
    </Panel>
  );
}

function ConfirmBar({
  totalPaise,
  isExpired,
  cartChanged,
  isSending,
  hasResult,
  onConfirm,
  onCancel,
}: {
  totalPaise: number;
  isExpired: boolean;
  cartChanged: boolean;
  isSending: boolean;
  hasResult: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const confirmDisabled = isExpired || cartChanged || isSending || hasResult;
  const cancelDisabled = isExpired || isSending || hasResult;

  let disabledReason: string | null = null;
  if (!hasResult) {
    if (isExpired) {
      disabledReason = "Confirmation expired. Ask to check out again.";
    } else if (cartChanged) {
      disabledReason =
        "Your cart changed since I last read it out. Listen again, then confirm.";
    }
  }

  return (
    <Panel className="sticky bottom-0 z-[var(--z-bar)] flex flex-col gap-3 pb-[calc(1rem+env(safe-area-inset-bottom))] md:static md:pb-5">
      {disabledReason && (
        <p className="text-sm text-alert">{disabledReason}</p>
      )}

      <p className="text-sm text-ink-soft">Confirm to place this order.</p>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Button
          variant="go"
          size="lg"
          disabled={confirmDisabled}
          loading={isSending}
          onClick={onConfirm}
          className="w-full sm:flex-1"
        >
          {isSending
            ? "Placing order"
            : `Confirm order · ${formatInr(paiseToRupees(totalPaise))}`}
        </Button>
        <Button
          variant="secondary"
          size="md"
          disabled={cancelDisabled}
          onClick={onCancel}
          className="w-full sm:w-auto"
        >
          Cancel
        </Button>
      </div>
    </Panel>
  );
}

interface CheckoutPageProps {
  cart: CartState | null;
  checkout: (CheckoutPayload & { payment_method?: string }) | null;
  orderResult: OrderResultPayload | null;
  isSending: boolean;
  isCheckoutOnly?: boolean;
  onConfirm: () => Promise<boolean>;
  onCancel: () => Promise<boolean>;
  onRemoveItem?: (itemId: string) => Promise<boolean>;
  onBackToVoice: () => void;
  onViewOrdersNow: () => void;
}

export function CheckoutPage({
  cart,
  checkout,
  orderResult,
  isSending,
  isCheckoutOnly = false,
  onConfirm,
  onCancel,
  onRemoveItem,
  onBackToVoice,
  onViewOrdersNow,
}: CheckoutPageProps) {
  const { selectedOperator } = useOperator();
  const { data: addresses } = useAddresses();
  const { data: preferences } = usePreferences();
  const { orderingMode } = useAgentStatus();
  const [addressSheetOpen, setAddressSheetOpen] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const expiresAt = checkout?.expires_at ?? 0;

  useEffect(() => {
    if (!expiresAt) return;
    const id = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => window.clearInterval(id);
  }, [expiresAt]);

  useEffect(() => {
    if (!orderResult && (!cart || cart.items.length === 0 || !checkout)) {
      onBackToVoice();
    }
  }, [cart, checkout, onBackToVoice, orderResult]);

  if (!orderResult && (!cart || cart.items.length === 0 || !checkout)) {
    return null;
  }

  const hasActiveCheckout = Boolean(cart && cart.items.length > 0 && checkout);
  const defaultAddress =
    addresses?.find((a) => a.is_default) ?? addresses?.[0] ?? null;
  const operatorLabel = selectedOperator?.label ?? "Swiggy";
  const remainingMs = checkout ? Math.max(0, checkout.expires_at - nowMs) : 0;
  const isExpired = remainingMs <= 0;
  const cartChanged = Boolean(
    cart &&
      checkout &&
      (cart.changed_since_heard || cart.summary_hash !== checkout.summary_hash),
  );
  const paymentMethod = checkout?.payment_method?.trim() || "Pay on delivery";
  const maxBudgetPaise = preferences?.budget_max_paise ?? null;
  const isOverBudget = Boolean(
    hasActiveCheckout &&
      cart &&
      typeof maxBudgetPaise === "number" &&
      maxBudgetPaise > 0 &&
      cart.total > maxBudgetPaise,
  );

  const handleCancel = async () => {
    await onCancel();
    onBackToVoice();
  };

  return (
    <div className="min-h-screen overflow-x-clip bg-bg text-ink">
      <PracticeBanner />

        <div className="mx-auto flex max-w-page flex-col gap-6 px-4 pb-8 pt-3 sm:px-8">
          <PageHeader
            onBack={onBackToVoice}
            backLabel="Back to voice"
            right={
              checkout ? (
                <ExpiryPill isExpired={isExpired} remainingMs={remainingMs} />
              ) : undefined
            }
          />

          <div className="space-y-1">
            <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
              Checkout
            </h1>
            <p className="text-sm text-ink-soft">
              {isCheckoutOnly
                ? "Review your order summary here, then tap Confirm order."
                : "I read this out loud. Check it here too."}
            </p>
          </div>

          {cartChanged && (
            <Banner variant="alert">
              Your cart changed since I last read it out. Listen again, then
              confirm.
            </Banner>
          )}

          {isOverBudget && cart && typeof maxBudgetPaise === "number" && (
            <Banner variant="alert">
              Over your budget of {formatInr(paiseToRupees(maxBudgetPaise))} by{" "}
              {formatInr(paiseToRupees(cart.total - maxBudgetPaise))}. You can
              still confirm this order.
            </Banner>
          )}

          {orderResult && (
            <Banner
              variant={orderResult.status === "placed" ? "info" : "alert"}
              title={
                orderResult.status === "placed"
                  ? orderingMode === "live"
                    ? "Order confirmed"
                    : "Practice order placed"
                  : orderResult.status === "ordering_disabled"
                    ? "Practice mode: nothing was ordered"
                    : orderResult.status === "timeout"
                      ? "Order timed out"
                      : orderResult.status === "failed"
                        ? "Order could not be placed"
                        : "Confirmation not accepted"
              }
            >
              <div className="flex flex-col gap-2">
                <span>
                  {orderResult.status === "placed" && orderResult.order_ref
                    ? historyStatusLine(orderResult)
                    : orderResult.status === "ordering_disabled"
                      ? "Practice mode: nothing was ordered."
                      : orderResult.message}
                </span>
                {orderResult.status === "placed" && (
                  <>
                    <span className="text-ink-soft">Taking you back home.</span>
                    <div>
                      <Button variant="go" size="lg" onClick={onViewOrdersNow}>
                        Go home now
                      </Button>
                    </div>
                  </>
                )}
                {orderResult.conflicts && orderResult.conflicts.length > 0 && (
                  <ul className="space-y-2 pt-1">
                    {orderResult.conflicts.map((conflict) => (
                      <li
                        key={conflict.item_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-field border border-alert/40 bg-surface px-3 py-2 text-sm"
                      >
                        <div className="min-w-0 flex-1">
                          <span className="font-semibold text-ink">
                            {conflict.name}
                          </span>
                          <span className="text-ink-soft">
                            {" "}
                            — {conflict.reason}
                          </span>
                        </div>
                        {onRemoveItem && (
                          <Button
                            variant="secondary"
                            size="sm"
                            aria-label={`Remove ${conflict.name}`}
                            onClick={() => void onRemoveItem(conflict.item_id)}
                          >
                            Remove
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                {(orderResult.status === "rejected" ||
                  orderResult.status === "timeout" ||
                  orderResult.status === "failed") && (
                  <div>
                    <Button variant="secondary" onClick={onBackToVoice}>
                      Try again
                    </Button>
                  </div>
                )}
              </div>
            </Banner>
          )}

          {hasActiveCheckout && cart && (
            <div className="grid grid-cols-1 gap-6 md:grid-cols-2 md:items-start">
              <OrderSummaryPanel cart={cart} />

              <div className="flex flex-col gap-4">
                <DeliverToPanel
                  address={defaultAddress}
                  onChangeClick={() => setAddressSheetOpen(true)}
                />

                <PaymentPanel method={paymentMethod} />

                {orderingMode === "simulated" && (
                  <Banner variant="info">
                    This order will be placed on {operatorLabel} (Practice).
                  </Banner>
                )}

                <ConfirmBar
                  totalPaise={cart.total}
                  isExpired={isExpired}
                  cartChanged={cartChanged}
                  isSending={isSending}
                  hasResult={Boolean(orderResult)}
                  onConfirm={() => void onConfirm()}
                  onCancel={() => void handleCancel()}
                />
              </div>
            </div>
          )}
        </div>

      <AddressSheet
        open={addressSheetOpen}
        onClose={() => setAddressSheetOpen(false)}
      />
    </div>
  );
}
