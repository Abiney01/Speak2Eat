import { useState } from "react";
import type { OrderRecord } from "../api";
import { useOrders } from "../hooks/useOrders";
import { Badge, Banner, Button, EmptyState, Money, Skeleton } from "./ui";

const INITIAL_VISIBLE_ORDERS = 10;

const dateFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

function formatOrderDate(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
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

function OrderRow({ order }: { order: OrderRecord }) {
  const [expanded, setExpanded] = useState(false);
  const itemSummary =
    order.items.length > 0
      ? order.items.map((item) => `${item.quantity} ${item.name}`).join(", ")
      : "No items recorded";

  return (
    <li className="py-2">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className="flex min-h-11 w-full flex-col gap-1 rounded-field px-2 py-2 text-left transition-colors duration-150 ease-out hover:bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink cursor-pointer"
      >
        <div className="flex w-full items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <span className="text-sm text-ink-soft">
              {formatOrderDate(order.placed_at)}
            </span>
            <Badge variant="neutral">{formatProvider(order.provider)}</Badge>
            {order.status.toUpperCase() === "SIMULATED" && (
              <Badge variant="neutral">Practice</Badge>
            )}
          </div>
          <Money
            amount={Number(order.total)}
            className="shrink-0 text-base font-semibold text-ink"
          />
        </div>
        <div className="flex w-full items-baseline justify-between gap-3">
          <span className="min-w-0 flex-1 truncate text-sm text-ink">
            {itemSummary}
          </span>
          <span className="shrink-0 text-xs font-medium text-ink-soft">
            {formatStatus(order.status)}
          </span>
        </div>
      </button>

      {expanded && order.items.length > 0 && (
        <ul className="mt-1 space-y-1 pl-2 pr-2 pb-2 text-sm text-ink-soft">
          {order.items.map((item) => (
            <li key={item.id} className="flex items-baseline justify-between gap-3">
              <span>
                {item.name} ×{item.quantity}
              </span>
              <Money amount={Number(item.price) * item.quantity} />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export interface OrderHistoryListProps {
  className?: string;
}

export function OrderHistoryList({ className }: OrderHistoryListProps) {
  const [limit, setLimit] = useState(INITIAL_VISIBLE_ORDERS);
  const { data, isLoading, isError, refetch } = useOrders(limit, 0);

  const orders = data?.items ?? [];
  const totalCount = data?.total ?? 0;
  const visibleOrders = orders.slice(0, limit);
  const hasMore = totalCount > visibleOrders.length;

  return (
    <section
      aria-label="Order history"
      className={["flex flex-col gap-3", className].filter(Boolean).join(" ")}
    >
      <h2 className="text-lg font-semibold text-ink">Order history</h2>

      {isLoading && (
        <div className="space-y-3" aria-busy="true">
          <Skeleton label="Loading orders" className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
        </div>
      )}

      {isError && (
        <Banner
          variant="alert"
          action={
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void refetch()}
            >
              Retry
            </Button>
          }
        >
          Unable to load order history.
        </Banner>
      )}

      {!isLoading && !isError && visibleOrders.length === 0 && (
        <EmptyState title="No orders yet" />
      )}

      {!isLoading && !isError && visibleOrders.length > 0 && (
        <>
          <ul className="divide-y divide-line">
            {visibleOrders.map((order) => (
              <OrderRow key={order.id} order={order} />
            ))}
          </ul>
          {hasMore && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setLimit((prev) => prev + INITIAL_VISIBLE_ORDERS)}
              className="self-start"
            >
              Show more
            </Button>
          )}
        </>
      )}
    </section>
  );
}
