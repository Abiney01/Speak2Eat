import { useRef, useState } from "react";
import type { OrderRecord } from "../api";
import { useCurrentUser } from "../hooks/useAuth";
import { useOrders } from "../hooks/useOrders";
import { Badge, Banner, Button, EmptyState, Money, Skeleton } from "./ui";

// Explicit IST timezone so SSR/browser/test locales format consistently.
const ORDER_TIME_ZONE = "Asia/Kolkata";

const dateTimeFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZone: ORDER_TIME_ZONE,
});

function formatOrderDate(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return dateTimeFormatter.format(parsed);
}

function formatProvider(provider: string): string {
  const upper = provider.toUpperCase();
  if (upper === "SWIGGY") return "Swiggy";
  if (upper === "ZOMATO") return "Zomato";
  if (!provider) return "Order";
  return provider.charAt(0).toUpperCase() + provider.slice(1).toLowerCase();
}

function formatStatusLabel(status: string): string {
  const upper = status.trim().toUpperCase();
  if (!upper) return "Unknown";
  if (upper === "SIMULATED") return "Placed";
  if (upper === "PLACED") return "Placed";
  if (upper === "FAILED") return "Failed";
  const cleaned = status.replace(/_/g, " ").trim().toLowerCase();
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

function navigateHome() {
  window.history.pushState({}, "", "/");
  window.dispatchEvent(new PopStateEvent("popstate"));
}

function OrderRow({ order }: { order: OrderRecord }) {
  const [expanded, setExpanded] = useState(false);
  const isSimulated = order.status.trim().toUpperCase() === "SIMULATED";
  const itemSummary =
    order.items.length > 0
      ? order.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")
      : "No items recorded";

  return (
    <li className="py-2">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className="flex min-h-11 w-full flex-col gap-1.5 rounded-field px-2 py-2 text-left transition-colors duration-150 ease-out hover:bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink cursor-pointer"
      >
        <div className="flex w-full items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="text-sm text-ink-soft">
              {formatOrderDate(order.placed_at)}
            </span>
            <Badge variant="neutral">{formatProvider(order.provider)}</Badge>
            {isSimulated && <Badge variant="neutral">Practice</Badge>}
            {/* Past FAILED or unknown statuses use neutral badges; chilli is reserved for live errors. */}
            <Badge variant="neutral">{formatStatusLabel(order.status)}</Badge>
          </div>
          <Money
            paise={order.total_paise}
            className="shrink-0 text-base font-semibold text-ink"
          />
        </div>
        <div className="flex w-full items-baseline justify-between gap-3">
          <span className="min-w-0 flex-1 truncate text-sm font-medium text-ink">
            {order.restaurant_name}
          </span>
        </div>
        <div className="w-full truncate text-sm text-ink-soft">
          {itemSummary}
        </div>
      </button>

      {expanded && order.items.length > 0 && (
        <ul className="mt-1 space-y-1 pl-2 pr-2 pb-2 text-sm text-ink-soft">
          {order.items.map((item) => (
            <li key={item.id} className="flex items-baseline justify-between gap-3">
              <span>
                {item.quantity} × {item.name}
              </span>
              <Money paise={item.price_paise * item.quantity} />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

interface OrderHistoryListProps {
  className?: string;
  onNavigateHome?: () => void;
  showHeading?: boolean;
}

export function OrderHistoryList({
  className,
  onNavigateHome,
  showHeading = true,
}: OrderHistoryListProps) {
  const { data: user, isLoading: isUserLoading } = useCurrentUser();
  const {
    data,
    isLoading: isOrdersLoading,
    isError,
    isFetchingNextPage,
    hasNextPage,
    fetchNextPage,
    refetch,
  } = useOrders(user?.user_id ?? null, !isUserLoading);
  const isLoading = isUserLoading || isOrdersLoading;
  const loadMoreRef = useRef<HTMLButtonElement>(null);

  const orders = data?.pages.flatMap((page) => page.items) ?? [];

  const handleLoadMore = async () => {
    await fetchNextPage();
    loadMoreRef.current?.focus();
  };

  return (
    <section
      aria-label="Order history"
      className={["flex flex-col gap-3", className].filter(Boolean).join(" ")}
    >
      {showHeading && (
        <h2 className="text-lg font-semibold text-ink">Order history</h2>
      )}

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
              className="min-h-11"
            >
              Retry
            </Button>
          }
        >
          Unable to load order history.
        </Banner>
      )}

      {!isLoading && !isError && orders.length === 0 && (
        <EmptyState
          title="No orders yet. Your first one will show up here."
          action={
            <Button
              variant="secondary"
              size="sm"
              onClick={() => (onNavigateHome ? onNavigateHome() : navigateHome())}
              className="min-h-11"
            >
              Back to home
            </Button>
          }
        />
      )}

      {!isLoading && orders.length > 0 && (
        <>
          <p className="sr-only" aria-live="polite">
            {isFetchingNextPage
              ? "Loading more orders."
              : `Showing ${orders.length} ${orders.length === 1 ? "order" : "orders"}.`}
          </p>
          <ul className="divide-y divide-line">
            {orders.map((order) => (
              <OrderRow key={order.id} order={order} />
            ))}
          </ul>
          {hasNextPage && (
            <Button
              ref={loadMoreRef}
              variant="secondary"
              size="sm"
              disabled={isFetchingNextPage}
              onClick={() => void handleLoadMore()}
              className="min-h-11 self-start"
            >
              {isFetchingNextPage ? "Loading" : "Load more"}
            </Button>
          )}
        </>
      )}
    </section>
  );
}
