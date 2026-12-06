import { useInfiniteQuery } from "@tanstack/react-query";
import { fetchOrders, type OrderListResponse } from "../api";

export const ORDERS_QUERY_KEY = ["orders"] as const;
export const ORDERS_PAGE_SIZE = 20;

export function ordersQueryKey(userId: string | number | null | undefined) {
  return [...ORDERS_QUERY_KEY, userId ?? "anon"] as const;
}

export function useOrders(
  userId: string | number | null | undefined = null,
  enabled = true,
) {
  return useInfiniteQuery<OrderListResponse>({
    queryKey: ordersQueryKey(userId),
    initialPageParam: null as string | null,
    enabled,
    queryFn: ({ pageParam }) =>
      fetchOrders({
        limit: ORDERS_PAGE_SIZE,
        cursor: typeof pageParam === "string" ? pageParam : null,
      }),
    getNextPageParam: (lastPage) =>
      lastPage.has_more && lastPage.next_cursor ? lastPage.next_cursor : undefined,
  });
}
