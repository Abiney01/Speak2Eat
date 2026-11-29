/** API client for Speak2Eat backend. */

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export interface AuthSessionResponse {
  user_id: string;
  session_id: string;
}

export interface LiveKitTokenResponse {
  token: string;
  url: string;
  room: string;
  identity: string;
}

export async function ensureAuthSession(): Promise<AuthSessionResponse> {
  const response = await fetch(`${API_BASE_URL}/api/auth/session`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
  });

  if (!response.ok) {
    throw new Error(`Failed to establish session: ${response.status}`);
  }

  return (await response.json()) as AuthSessionResponse;
}

export async function fetchLiveKitToken(): Promise<LiveKitTokenResponse> {
  await ensureAuthSession();

  const response = await fetch(`${API_BASE_URL}/api/livekit/token`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
  });

  if (!response.ok) {
    throw new Error(`Failed to fetch LiveKit token: ${response.status}`);
  }

  return (await response.json()) as LiveKitTokenResponse;
}
