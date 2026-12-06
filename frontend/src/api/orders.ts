/** Order history API calls. */

import { API_BASE_URL, ApiError, readErrorMessage } from "./client";

interface OrderItemRecord {
  id: number;
  name: string;
  quantity: number;
  price: string | number;
}

export interface OrderRecord {
  id: number;
  provider: string;
  provider_order_ref: string | null;
  status: string;
  total: string | number;
  placed_at: string;
  items: OrderItemRecord[];
}

export interface OrderListResponse {
  items: OrderRecord[];
  total: number;
  limit: number;
  offset: number;
}

export async function fetchOrders(
  limit = 20,
  offset = 0,
): Promise<OrderListResponse> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  const response = await fetch(`${API_BASE_URL}/api/orders?${params.toString()}`, {
    method: "GET",
    credentials: "include",
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load order history."),
      response.status,
    );
  }
  return (await response.json()) as OrderListResponse;
}
