/** API client for Speak2Eat backend. */

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export interface LiveKitTokenResponse {
  token: string;
  url: string;
  room: string;
  identity: string;
}

export async function fetchLiveKitToken(
  room = "speak2eat-room",
  identity?: string,
): Promise<LiveKitTokenResponse> {
  const response = await fetch(`${API_BASE_URL}/api/livekit/token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(identity ? { room, identity } : { room }),
  });

  if (!response.ok) {
    throw new Error(`Failed to fetch LiveKit token: ${response.status}`);
  }

  return (await response.json()) as LiveKitTokenResponse;
}
