import { useState } from "react";
import type { OrderRecord } from "../api";
import { Badge, Icon, Money, PriceRow } from "./ui";

const dateFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

function formatRelativeOrderDate(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;

  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const startOfOrder = new Date(
    parsed.getFullYear(),
    parsed.getMonth(),
    parsed.getDate(),
  );
  const diffDays = Math.round(
    (startOfToday.getTime() - startOfOrder.getTime()) / (1000 * 60 * 60 * 24),
  );

  if (diffDays === 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  if (diffDays > 1 && diffDays < 7) return `${diffDays} days ago`;
  return dateFormatter.format(parsed);
}

function formatProvider(provider: string): string {
  const upper = provider.toUpperCase();
  if (upper === "SWIGGY") return "Swiggy";
  if (upper === "ZOMATO") return "Zomato";
  if (!provider) return "Order";
  return provider.charAt(0).toUpperCase() + provider.slice(1).toLowerCase();
}

function formatStatus(status: string): string {
  if (!status) return "Unknown";
  const cleaned = status.replace(/_/g, " ").trim().toLowerCase();
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

export interface OrderRowProps {
  order: OrderRecord;
}

export function OrderRow({ order }: OrderRowProps) {
  const [expanded, setExpanded] = useState(false);
  const itemSummary =
    order.items.length > 0
      ? order.items.map((item) => `${item.quantity} ${item.name}`).join(", ")
      : "No items recorded";

  const orderNumber = order.provider_order_ref
    ? `#${order.provider_order_ref}`
    : `Order #${order.id}`;
  const isSimulated = order.status.toUpperCase() === "SIMULATED";

  return (
    <li className="py-1.5">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className="flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 rounded-field px-2 py-2 text-left transition-colors duration-150 ease-out hover:bg-tint/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
      >
        <div className="flex min-w-0 flex-1 items-start gap-2.5">
          <Icon size="sm" className="mt-0.5 shrink-0 text-ink-soft">
            <svg viewBox="0 0 20 20" fill="none">
              <path
                d="M3 3.5h2l1.6 8.2a1 1 0 0 0 1 .8h7.3a1 1 0 0 0 1-.8l1.1-5.2H6.1"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="8" cy="15.75" r="1.25" fill="currentColor" />
              <circle cx="14.5" cy="15.75" r="1.25" fill="currentColor" />
            </svg>
          </Icon>

          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="truncate text-sm font-semibold text-ink tabular-nums">
                {orderNumber}
              </span>
              {isSimulated && <Badge variant="tint">Practice</Badge>}
            </div>
            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs text-ink-soft">
              <span>{formatRelativeOrderDate(order.placed_at)}</span>
              <span className="truncate">
                · {formatProvider(order.provider)} · {itemSummary}
              </span>
              <span className="font-medium">· {formatStatus(order.status)}</span>
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <Money
            amount={Number(order.total)}
            className="text-base font-semibold text-ink"
          />
          <Icon
            size="sm"
            className={[
              "text-ink-soft transition-transform duration-150 ease-out motion-reduce:transition-none",
              expanded ? "rotate-180" : "",
            ].join(" ")}
          >
            <svg viewBox="0 0 20 20" fill="none">
              <path
                d="m5.5 7.75 4.5 4.5 4.5-4.5"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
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
                    {item.name} ×{item.quantity}
                  </span>
                  <Money amount={Number(item.price) * item.quantity} />
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-ink-soft">No items recorded.</p>
          )}
          <div className="mt-2 border-t border-tint-strong pt-2">
            <PriceRow label="Total" amount={Number(order.total)} emphasis />
          </div>
        </div>
      )}
    </li>
  );
}
