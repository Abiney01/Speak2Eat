import { useEffect, useRef, useState, type MouseEvent } from "react";
import { useCurrentUser } from "../hooks/useAuth";
import { useOrders } from "../hooks/useOrders";
import { OrderRow } from "./OrderRow";
import { Banner, Button, ClockIcon, EmptyState, Icon, Panel, Skeleton } from "./ui";

const COMPACT_LIMIT = 3;

function navigateHome() {
  window.history.pushState({}, "", "/");
  window.dispatchEvent(new PopStateEvent("popstate"));
}

interface OrderHistoryListProps {
  compact?: boolean;
  hideHeader?: boolean;
  onViewAll?: () => void;
  className?: string;
  onNavigateHome?: () => void;
  showHeading?: boolean;
  highlightNewest?: boolean;
  previousTopOrderId?: number | null;
  wasEmptyBefore?: boolean;
  onClearHighlight?: () => void;
}

export function OrderHistoryList({
  compact = false,
  hideHeader = false,
  onViewAll,
  className,
  onNavigateHome,
  highlightNewest = false,
  previousTopOrderId = null,
  wasEmptyBefore = false,
  onClearHighlight,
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
  const refetchedOnceRef = useRef(false);
  const [highlightDismissed, setHighlightDismissed] = useState(false);

  const allOrders = data?.pages.flatMap((page) => page.items) ?? [];
  const orders = compact ? allOrders.slice(0, COMPACT_LIMIT) : allOrders;
  const canHighlightFirst =
    !compact &&
    highlightNewest &&
    !highlightDismissed &&
    orders.length > 0 &&
    (previousTopOrderId !== null
      ? orders[0].id !== previousTopOrderId
      : wasEmptyBefore);

  useEffect(() => {
    if (!highlightNewest || compact || isLoading || isError || refetchedOnceRef.current) {
      return;
    }
    const shouldRefetch =
      previousTopOrderId !== null
        ? orders.length === 0 || orders[0].id === previousTopOrderId
        : wasEmptyBefore && orders.length === 0;
    if (!shouldRefetch) return;
    const timerId = window.setTimeout(() => {
      refetchedOnceRef.current = true;
      void refetch();
    }, 500);
    return () => window.clearTimeout(timerId);
  }, [
    compact,
    highlightNewest,
    isError,
    isLoading,
    orders,
    previousTopOrderId,
    refetch,
    wasEmptyBefore,
  ]);

  const handleViewAllClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (!onViewAll) return;
    event.preventDefault();
    onViewAll();
  };

  const handleLoadMore = async () => {
    await fetchNextPage();
    loadMoreRef.current?.focus();
  };

  const content = (
    <>
      {!hideHeader && (
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            {compact && (
              <Icon size="md" className="text-ink-soft">
                <ClockIcon />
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
              className="inline-flex min-h-11 items-center rounded-field px-2 text-sm font-medium text-ink-soft transition-colors motion-reduce:transition-none hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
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
            compact ? undefined : (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => (onNavigateHome ? onNavigateHome() : navigateHome())}
                className="min-h-11"
              >
                Back to home
              </Button>
            )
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
            {orders.map((order, idx) => (
              <OrderRow
                key={order.id}
                order={order}
                highlighted={canHighlightFirst && idx === 0}
                onInteract={() => {
                  setHighlightDismissed(true);
                  onClearHighlight?.();
                }}
              />
            ))}
          </ul>
          {!compact && hasNextPage && (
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
