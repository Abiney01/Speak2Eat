/** Order history API calls and defensive response parsing. */

import { API_BASE_URL, ApiError, readErrorMessage } from "./client";

const MAX_SAFE_PAISE = 2_000_000_000;
const MAX_PG_INT = 2_147_483_647;

export interface OrderItemRecord {
  id: number;
  item_id: string;
  name: string;
  quantity: number;
  price_paise: number;
}

export interface OrderRecord {
  id: number;
  provider: string;
  status: string;
  total_paise: number;
  restaurant_id: string;
  restaurant_name: string;
  placed_at: string;
  items: OrderItemRecord[];
}

export interface OrderListResponse {
  items: OrderRecord[];
  next_cursor: string | null;
  has_more: boolean;
}

function isSafeIntInRange(value: unknown, min: number, max: number): value is number {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    Number.isSafeInteger(value) &&
    value >= min &&
    value <= max
  );
}

function parseOrderItem(raw: unknown): OrderItemRecord | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (
    !isSafeIntInRange(r.id, 1, MAX_PG_INT) ||
    typeof r.item_id !== "string" ||
    typeof r.name !== "string" ||
    !r.name.trim() ||
    !isSafeIntInRange(r.quantity, 1, 1000) ||
    !isSafeIntInRange(r.price_paise, 0, MAX_SAFE_PAISE)
  ) {
    return null;
  }
  return {
    id: r.id,
    item_id: r.item_id,
    name: r.name,
    quantity: r.quantity,
    price_paise: r.price_paise,
  };
}

function parseOrderRecord(raw: unknown): OrderRecord | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (
    !isSafeIntInRange(r.id, 1, MAX_PG_INT) ||
    typeof r.provider !== "string" ||
    !r.provider.trim() ||
    typeof r.status !== "string" ||
    !r.status.trim() ||
    !isSafeIntInRange(r.total_paise, 0, MAX_SAFE_PAISE) ||
    typeof r.restaurant_id !== "string" ||
    typeof r.restaurant_name !== "string" ||
    typeof r.placed_at !== "string" ||
    !Array.isArray(r.items)
  ) {
    return null;
  }
  const items: OrderItemRecord[] = [];
  for (const rawItem of r.items) {
    const parsedItem = parseOrderItem(rawItem);
    if (!parsedItem) return null;
    items.push(parsedItem);
  }
  return {
    id: r.id,
    provider: r.provider,
    status: r.status,
    total_paise: r.total_paise,
    restaurant_id: r.restaurant_id,
    restaurant_name: r.restaurant_name,
    placed_at: r.placed_at,
    items,
  };
}

export function parseOrderListResponse(raw: unknown): OrderListResponse {
  if (typeof raw !== "object" || raw === null) {
    throw new Error("Invalid order history response.");
  }
  const r = raw as Record<string, unknown>;
  if (!Array.isArray(r.items)) {
    throw new Error("Invalid order history items.");
  }
  const items: OrderRecord[] = [];
  let droppedCount = 0;
  for (const row of r.items) {
    const parsed = parseOrderRecord(row);
    if (parsed) {
      items.push(parsed);
    } else {
      droppedCount += 1;
    }
  }
  if (droppedCount > 0) {
    console.warn(`Dropped ${droppedCount} invalid order row(s).`);
  }
  const nextCursor = typeof r.next_cursor === "string" && r.next_cursor.length > 0
    ? r.next_cursor
    : null;
  const hasMore = typeof r.has_more === "boolean" ? r.has_more : false;
  return {
    items,
    next_cursor: hasMore ? nextCursor : null,
    has_more: hasMore && nextCursor !== null,
  };
}

export async function fetchOrders(
  paramsInput: { limit?: number; cursor?: string | null } = {},
): Promise<OrderListResponse> {
  const limit = paramsInput.limit ?? 20;
  const params = new URLSearchParams({ limit: String(limit) });
  if (paramsInput.cursor) {
    params.set("cursor", paramsInput.cursor);
  }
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
  return parseOrderListResponse(await response.json());
}
