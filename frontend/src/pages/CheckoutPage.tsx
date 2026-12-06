import { useEffect, useState } from "react";
import type { DeliveryAddress } from "../api";
import { AppShell } from "../components/AppShell";
import { PracticeBanner } from "../components/PracticeBanner";
import { Badge, Banner, Button, Money, Panel } from "../components/ui";
import { paiseToRupees, type CartState } from "../hooks/useCart";
import { useAgentStatus } from "../hooks/useAgentStatus";
import type { CheckoutPayload, OrderResultPayload } from "../hooks/useCheckout";
import { useOperator } from "../hooks/useOperators";
import { useAddresses } from "../hooks/useProfile";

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
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function formatAddress(addr: DeliveryAddress | null): string {
  if (!addr) return "No default delivery address saved.";
  return [addr.label, addr.line1, addr.line2, addr.city, addr.pincode]
    .filter(Boolean)
    .join(", ");
}

function CheckoutSummary({
  cart,
  operatorLabel,
  defaultAddress,
}: {
  cart: CartState;
  operatorLabel: string;
  defaultAddress: DeliveryAddress | null;
}) {
  return (
    <Panel className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-ink">Confirm order</h1>
          <p className="text-sm text-ink-soft">
            I read this out loud. Check it here too.
          </p>
        </div>
        <Badge variant="neutral">{operatorLabel}</Badge>
      </div>

      <div className="border-t border-line pt-3">
        <p className="text-sm font-medium text-ink-soft">
          Restaurant / provider:{" "}
          <span className="text-ink">
            {cart.provider === "mock" ? "Mock kitchen" : cart.provider}
          </span>
        </p>
      </div>

      <ul className="divide-y divide-line">
        {cart.items.map((item) => (
          <li
            key={item.id}
            className="flex items-baseline justify-between gap-3 py-2 text-base"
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

      <dl className="space-y-1.5 border-t border-line pt-3 text-sm">
        <div className="flex items-center justify-between text-ink-soft">
          <dt>Subtotal</dt>
          <dd>
            <Money amount={paiseToRupees(cart.subtotal)} />
          </dd>
        </div>
        <div className="flex items-center justify-between text-ink-soft">
          <dt>Delivery &amp; fees</dt>
          <dd>
            <Money amount={paiseToRupees(cart.fees)} />
          </dd>
        </div>
        <div className="flex items-center justify-between pt-1 text-base font-semibold text-ink">
          <dt>Total</dt>
          <dd>
            <Money amount={paiseToRupees(cart.total)} />
          </dd>
        </div>
      </dl>

      <div className="space-y-1.5 border-t border-line pt-3 text-sm">
        <p className="text-ink-soft">
          Delivery address:{" "}
          <span className="text-ink">{formatAddress(defaultAddress)}</span>
        </p>
        <p className="text-ink-soft">
          Payment method: <span className="text-ink">Pay on delivery</span>
        </p>
      </div>
    </Panel>
  );
}

function ConfirmBar({
  expiresAt,
  cartChanged,
  isSending,
  hasResult,
  onConfirm,
  onCancel,
}: {
  expiresAt: number;
  cartChanged: boolean;
  isSending: boolean;
  hasResult: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const id = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => window.clearInterval(id);
  }, [expiresAt]);

  const remainingMs = Math.max(0, expiresAt - nowMs);
  const isExpired = remainingMs <= 0;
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
    <Panel className="flex flex-col gap-3">
      <div className="flex items-center justify-between text-sm">
        <span className="text-ink-soft">
          {isExpired
            ? "Confirmation expired"
            : `Expires in ${formatCountdown(remainingMs)}`}
        </span>
      </div>

      {disabledReason && (
        <p className="text-sm text-ink-soft">{disabledReason}</p>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Button
          variant="go"
          size="lg"
          disabled={confirmDisabled}
          loading={isSending}
          onClick={onConfirm}
          className="w-full sm:flex-1"
        >
          {isSending ? "Placing order" : "Confirm order"}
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
  checkout: CheckoutPayload | null;
  orderResult: OrderResultPayload | null;
  isSending: boolean;
  onConfirm: () => Promise<boolean>;
  onCancel: () => Promise<boolean>;
  onBackToVoice: () => void;
}

export function CheckoutPage({
  cart,
  checkout,
  orderResult,
  isSending,
  onConfirm,
  onCancel,
  onBackToVoice,
}: CheckoutPageProps) {
  const { selectedOperator } = useOperator();
  const { data: addresses } = useAddresses();
  const { orderingMode } = useAgentStatus();

  const defaultAddress =
    addresses?.find((a) => a.is_default) ?? addresses?.[0] ?? null;

  useEffect(() => {
    if (!cart || cart.items.length === 0 || !checkout) {
      onBackToVoice();
    }
  }, [cart, checkout, onBackToVoice]);

  if (!cart || cart.items.length === 0 || !checkout) {
    return null;
  }

  const cartChanged =
    cart.changed_since_heard || cart.summary_hash !== checkout.summary_hash;

  const handleCancel = async () => {
    await onCancel();
    onBackToVoice();
  };

  return (
    <AppShell banner={<PracticeBanner />}>
      <div className="mx-auto flex w-full max-w-xl flex-col gap-4">
        <div>
          <button
            type="button"
            onClick={onBackToVoice}
            className="inline-flex min-h-11 items-center text-sm font-medium text-ink underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink cursor-pointer"
          >
            Back to voice
          </button>
        </div>

        {cartChanged && (
          <Banner variant="alert">
            Your cart changed since I last read it out. Listen again, then
            confirm.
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
              <span className="text-ink">
                {orderResult.status === "placed" && orderResult.order_ref
                  ? historyStatusLine(orderResult)
                  : orderResult.status === "ordering_disabled"
                    ? "Practice mode: nothing was ordered."
                    : orderResult.message}
              </span>
              {(orderResult.status === "rejected" ||
                orderResult.status === "timeout" ||
                orderResult.status === "failed") && (
                <div>
                  <Button
                    variant="secondary"
                    onClick={onBackToVoice}
                  >
                    Try again
                  </Button>
                </div>
              )}
            </div>
          </Banner>
        )}

        <CheckoutSummary
          cart={cart}
          operatorLabel={selectedOperator?.label ?? "Swiggy"}
          defaultAddress={defaultAddress}
        />

        <ConfirmBar
          expiresAt={checkout.expires_at}
          cartChanged={cartChanged}
          isSending={isSending}
          hasResult={Boolean(orderResult)}
          onConfirm={() => void onConfirm()}
          onCancel={() => void handleCancel()}
        />
      </div>
    </AppShell>
  );
}
