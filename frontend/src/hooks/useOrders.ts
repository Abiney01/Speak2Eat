import { useQuery } from "@tanstack/react-query";
import { fetchOrders, type OrderListResponse } from "../api";

export const ORDERS_QUERY_KEY = ["orders"] as const;

export function useOrders(limit = 20, offset = 0) {
  return useQuery<OrderListResponse>({
    queryKey: [...ORDERS_QUERY_KEY, limit, offset],
    queryFn: () => fetchOrders(limit, offset),
  });
}
