import { useState, type MouseEvent } from "react";
import { useOrders } from "../hooks/useOrders";
import { OrderRow } from "./OrderRow";
import { Banner, Button, EmptyState, Icon, Panel, Skeleton } from "./ui";

const INITIAL_VISIBLE_ORDERS = 10;
const COMPACT_LIMIT = 3;

interface OrderHistoryListProps {
  compact?: boolean;
  hideHeader?: boolean;
  onViewAll?: () => void;
  className?: string;
}

export function OrderHistoryList({
  compact = false,
  hideHeader = false,
  onViewAll,
  className,
}: OrderHistoryListProps) {
  const [limit, setLimit] = useState(
    compact ? COMPACT_LIMIT : INITIAL_VISIBLE_ORDERS,
  );
  const { data, isLoading, isError, refetch } = useOrders(limit, 0);

  const orders = data?.items ?? [];
  const totalCount = data?.total ?? 0;
  const visibleOrders = orders.slice(0, limit);
  const hasMore = !compact && totalCount > visibleOrders.length;

  const handleViewAllClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (!onViewAll) return;
    event.preventDefault();
    onViewAll();
  };

  const content = (
    <>
      {!hideHeader && (
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            {compact && (
              <Icon size="md" className="text-ink-soft">
                <svg viewBox="0 0 20 20" fill="none">
                  <circle
                    cx="10"
                    cy="10"
                    r="7"
                    stroke="currentColor"
                    strokeWidth="1.6"
                  />
                  <path
                    d="M10 6.25V10l2.5 1.5"
                    stroke="currentColor"
                    strokeWidth="1.6"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </Icon>
            )}
            <h2
              className={
                compact
                  ? "text-xl font-semibold text-ink"
                  : "text-lg font-semibold text-ink"
              }
            >
              {compact ? "Recent orders" : "Order history"}
            </h2>
          </div>

          {compact && (
            <a
              href="/history"
              onClick={handleViewAllClick}
              className="inline-flex min-h-11 items-center rounded-field px-2 text-sm font-medium text-ink-soft transition-colors hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
            >
              View all
            </a>
          )}
        </div>
      )}

      {isLoading && (
        <div className="space-y-3" aria-busy="true">
          <Skeleton label="Loading orders" className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
          {!compact && <Skeleton className="h-12 w-full" />}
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
              Load more
            </Button>
          )}
        </>
      )}
    </>
  );

  if (compact) {
    return (
      <Panel
        aria-label="Recent orders"
        className={["flex flex-col gap-3", className].filter(Boolean).join(" ")}
      >
        {content}
      </Panel>
    );
  }

  return (
    <section
      aria-label="Order history"
      className={["flex flex-col gap-3", className].filter(Boolean).join(" ")}
    >
      {content}
    </section>
  );
}
