/** API client for Speak2Eat backend. */

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

const JSON_CSRF_HEADERS = {
  "Content-Type": "application/json",
  "X-Requested-With": "Speak2Eat",
};

export interface AuthUser {
  user_id: string;
  email: string;
}

export interface LiveKitTokenResponse {
  token: string;
  url: string;
  room: string;
  identity: string;
}

export type OperatorProvider = "SWIGGY" | "ZOMATO";

export interface OperatorStatus {
  provider: OperatorProvider;
  label: string;
  connected: boolean;
  mode: string;
}

export interface UserProfile {
  user_id: string;
  email: string;
  name: string | null;
  phone: string | null;
}

export interface ProfileUpdatePayload {
  name?: string | null;
  phone?: string | null;
}

export interface DeliveryAddress {
  id: number;
  label: string;
  line1: string;
  line2: string | null;
  city: string;
  pincode: string;
  is_default: boolean;
  created_at: string;
}

export interface AddressCreatePayload {
  label: string;
  line1: string;
  line2?: string | null;
  city: string;
  pincode: string;
  is_default?: boolean;
}

export interface AddressUpdatePayload {
  label?: string;
  line1?: string;
  line2?: string | null;
  city?: string;
  pincode?: string;
  is_default?: boolean;
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function readErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail) {
      return body.detail;
    }
  } catch {
    // Ignore non-JSON error responses.
  }
  return fallback;
}

export async function fetchCurrentUser(): Promise<AuthUser | null> {
  const response = await fetch(`${API_BASE_URL}/api/auth/me`, {
    method: "GET",
    credentials: "include",
  });

  if (response.status === 401) {
    return null;
  }
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, `Failed to verify session: ${response.status}`),
      response.status,
    );
  }
  return (await response.json()) as AuthUser;
}

export async function registerUser(
  email: string,
  password: string,
): Promise<AuthUser> {
  const response = await fetch(`${API_BASE_URL}/api/auth/register`, {
    method: "POST",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to complete registration."),
      response.status,
    );
  }
  return (await response.json()) as AuthUser;
}

export async function loginUser(
  email: string,
  password: string,
): Promise<AuthUser> {
  const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Invalid email or password"),
      response.status,
    );
  }
  return (await response.json()) as AuthUser;
}

export async function logoutUser(): Promise<void> {
  await fetch(`${API_BASE_URL}/api/auth/logout`, {
    method: "POST",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify({}),
  });
}

export async function deleteMyData(password: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/auth/me`, {
    method: "DELETE",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify({ password }),
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to delete account data."),
      response.status,
    );
  }
}

export async function fetchLiveKitToken(): Promise<LiveKitTokenResponse> {
  const response = await fetch(`${API_BASE_URL}/api/livekit/token`, {
    method: "POST",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify({}),
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, `Failed to fetch LiveKit token: ${response.status}`),
      response.status,
    );
  }

  return (await response.json()) as LiveKitTokenResponse;
}

export async function releaseLiveKitSession(room: string): Promise<void> {
  if (!room) return;
  try {
    await fetch(`${API_BASE_URL}/api/livekit/release`, {
      method: "POST",
      credentials: "include",
      keepalive: true,
      headers: JSON_CSRF_HEADERS,
      body: JSON.stringify({ room }),
    });
  } catch {
    // Best-effort slot release; server TTL also expires abandoned slots.
  }
}

export async function fetchOperators(): Promise<OperatorStatus[]> {
  const response = await fetch(`${API_BASE_URL}/api/operators`, {
    method: "GET",
    credentials: "include",
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load operators."),
      response.status,
    );
  }
  return (await response.json()) as OperatorStatus[];
}

export async function connectOperator(
  provider: OperatorProvider,
  credential: string,
): Promise<OperatorStatus> {
  const response = await fetch(
    `${API_BASE_URL}/api/operators/${encodeURIComponent(provider)}/connect`,
    {
      method: "POST",
      credentials: "include",
      headers: JSON_CSRF_HEADERS,
      body: JSON.stringify({ credential }),
    },
  );

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to connect operator."),
      response.status,
    );
  }
  return (await response.json()) as OperatorStatus;
}

export async function disconnectOperator(
  provider: OperatorProvider,
): Promise<OperatorStatus> {
  const response = await fetch(
    `${API_BASE_URL}/api/operators/${encodeURIComponent(provider)}/connect`,
    {
      method: "DELETE",
      credentials: "include",
      headers: JSON_CSRF_HEADERS,
    },
  );

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to disconnect operator."),
      response.status,
    );
  }
  return (await response.json()) as OperatorStatus;
}

export async function fetchProfile(): Promise<UserProfile> {
  const response = await fetch(`${API_BASE_URL}/api/me/profile`, {
    method: "GET",
    credentials: "include",
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load profile."),
      response.status,
    );
  }
  return (await response.json()) as UserProfile;
}

export async function updateProfile(
  payload: ProfileUpdatePayload,
): Promise<UserProfile> {
  const response = await fetch(`${API_BASE_URL}/api/me/profile`, {
    method: "PATCH",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to update profile."),
      response.status,
    );
  }
  return (await response.json()) as UserProfile;
}

export async function fetchAddresses(): Promise<DeliveryAddress[]> {
  const response = await fetch(`${API_BASE_URL}/api/me/addresses`, {
    method: "GET",
    credentials: "include",
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load addresses."),
      response.status,
    );
  }
  return (await response.json()) as DeliveryAddress[];
}

export async function createAddress(
  payload: AddressCreatePayload,
): Promise<DeliveryAddress> {
  const response = await fetch(`${API_BASE_URL}/api/me/addresses`, {
    method: "POST",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to save address."),
      response.status,
    );
  }
  return (await response.json()) as DeliveryAddress;
}

export async function updateAddress(
  addressId: number,
  payload: AddressUpdatePayload,
): Promise<DeliveryAddress> {
  const response = await fetch(
    `${API_BASE_URL}/api/me/addresses/${encodeURIComponent(String(addressId))}`,
    {
      method: "PATCH",
      credentials: "include",
      headers: JSON_CSRF_HEADERS,
      body: JSON.stringify(payload),
    },
  );

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to update address."),
      response.status,
    );
  }
  return (await response.json()) as DeliveryAddress;
}

export interface OrderItemRecord {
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
