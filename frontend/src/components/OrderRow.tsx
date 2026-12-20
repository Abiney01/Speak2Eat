import { useState } from "react";
import type { OrderRecord } from "../api";
import { formatRelativeOrderDate, paiseToRupees } from "../utils/format";
import { Badge, CartIcon, ChevronDownIcon, Icon, Money, PriceRow } from "./ui";

function formatProvider(provider: string): string {
  const upper = provider.toUpperCase();
  if (upper === "SWIGGY") return "Swiggy";
  if (upper === "ZOMATO") return "Zomato";
  if (!provider) return "Order";
  return provider.charAt(0).toUpperCase() + provider.slice(1).toLowerCase();
}

function formatStatus(status: string): string {
  const upper = status.trim().toUpperCase();
  if (!upper) return "Unknown";
  if (upper === "SIMULATED" || upper === "PLACED") return "Placed";
  if (upper === "FAILED") return "Failed";
  const cleaned = status.replace(/_/g, " ").trim().toLowerCase();
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

interface OrderRowProps {
  order: OrderRecord;
  highlighted?: boolean;
  onInteract?: () => void;
}

export function OrderRow({
  order,
  highlighted = false,
  onInteract,
}: OrderRowProps) {
  const [expanded, setExpanded] = useState(false);
  const itemSummary =
    order.items.length > 0
      ? order.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")
      : "No items recorded";

  const isSimulated = order.status.toUpperCase() === "SIMULATED";

  return (
    <li className="py-1.5">
      <button
        type="button"
        onClick={() => {
          onInteract?.();
          setExpanded((prev) => !prev);
        }}
        aria-expanded={expanded}
        className={[
          "flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 rounded-field px-2 py-2 text-left transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none hover:bg-tint/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
          highlighted ? "bg-tint border border-line-strong" : "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        <div className="flex min-w-0 flex-1 items-start gap-2.5">
          <Icon size="sm" className="mt-0.5 shrink-0 text-ink-soft">
            <CartIcon />
          </Icon>

          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="truncate text-sm font-semibold text-ink">
                {order.restaurant_name}
              </span>
              {isSimulated && <Badge variant="tint">Practice</Badge>}
            </div>
            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs text-ink-soft">
              <span>{formatRelativeOrderDate(order.placed_at)}</span>
              <span>·</span>
              <span>{formatProvider(order.provider)}</span>
              <span>·</span>
              <span className="truncate">{itemSummary}</span>
              <Badge variant="neutral">{formatStatus(order.status)}</Badge>
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <Money
            paise={order.total_paise}
            className="text-base font-semibold text-ink"
          />
          <Icon
            size="sm"
            className={[
              "text-ink-soft transition-transform duration-(--dur-fast) ease-out motion-reduce:transition-none",
              expanded ? "rotate-180" : "",
            ].join(" ")}
          >
            <ChevronDownIcon strokeWidth="1.6" className="" />
          </Icon>
        </div>
      </button>

      {expanded && (
        <div className="mt-1 rounded-field bg-tint px-3 py-2.5 text-sm">
          {order.items.length > 0 ? (
            <ul className="space-y-1.5 text-ink">
              {order.items.map((item) => (
                <li
                  key={item.id}
                  className="flex items-baseline justify-between gap-3"
                >
                  <span>
                    {item.quantity} × {item.name}
                  </span>
                  <Money paise={item.price_paise * item.quantity} />
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-ink-soft">No items recorded.</p>
          )}
          <div className="mt-2 border-t border-tint-strong pt-2">
            <PriceRow label="Total" amount={paiseToRupees(order.total_paise)} emphasis />
          </div>
        </div>
      )}
    </li>
  );
}
