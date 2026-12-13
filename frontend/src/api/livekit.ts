/** LiveKit session token and release API calls. */

import {
  API_BASE_URL,
  ApiError,
  JSON_CSRF_HEADERS,
  readErrorMessage,
} from "./client";

interface LiveKitTokenResponse {
  token: string;
  url: string;
  room: string;
  identity: string;
  session_id?: string;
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
