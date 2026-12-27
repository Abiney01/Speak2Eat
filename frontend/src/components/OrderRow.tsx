import { useState } from "react";
import type { OrderRecord } from "../api";
import { formatOrderTimeIst, formatRelativeOrderDate } from "../utils/format";
import { Badge, ChevronDownIcon, Icon, Money } from "./ui";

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
  if (upper === "SIMULATED") return "Practice";
  if (upper === "PLACED") return "Placed";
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

  const normalizedStatus = order.status.trim().toUpperCase();
  const isSimulated = normalizedStatus === "SIMULATED";
  const showCollapsedStatusBadge =
    normalizedStatus !== "PLACED" && normalizedStatus !== "SIMULATED";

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
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate text-sm font-semibold text-ink">
              {order.restaurant_name}
            </span>
            {isSimulated && <Badge variant="neutral">Practice</Badge>}
            {showCollapsedStatusBadge && (
              <Badge variant="neutral">{formatStatus(order.status)}</Badge>
            )}
          </div>
          <p className="text-xs text-ink-soft">
            {formatRelativeOrderDate(order.placed_at)} · {formatProvider(order.provider)}
          </p>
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
        <div className="mt-1 rounded-field bg-bg px-3 py-2.5 text-sm">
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
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2 text-xs text-ink-soft">
            <span>{formatOrderTimeIst(order.placed_at)}</span>
            <span>{formatStatus(order.status)}</span>
          </div>
        </div>
      )}
    </li>
  );
}
