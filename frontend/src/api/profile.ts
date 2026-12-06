/** User profile and delivery address API calls. */

import {
  API_BASE_URL,
  ApiError,
  JSON_CSRF_HEADERS,
  readErrorMessage,
} from "./client";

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

interface AddressUpdatePayload {
  label?: string;
  line1?: string;
  line2?: string | null;
  city?: string;
  pincode?: string;
  is_default?: boolean;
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
