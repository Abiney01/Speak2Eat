/** Authentication and account lifecycle API calls. */

import {
  API_BASE_URL,
  ApiError,
  JSON_CSRF_HEADERS,
  readErrorMessage,
} from "./client";

export interface AuthUser {
  user_id: string;
  email: string;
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
