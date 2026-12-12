/** User taste preferences API calls. */

import {
  API_BASE_URL,
  ApiError,
  JSON_CSRF_HEADERS,
  readErrorMessage,
} from "./client";

export interface PreferenceRecord {
  user_id: number;
  cuisines: string[];
  spice_level: string | null;
  diet: string | null;
  budget: number | null;
  dislikes: string[];
}

export interface PreferenceUpdatePayload {
  cuisines?: string[] | null;
  spice_level?: string | null;
  diet?: string | null;
  budget?: number | null;
  dislikes?: string[] | null;
}

export async function fetchPreferences(): Promise<PreferenceRecord> {
  const response = await fetch(`${API_BASE_URL}/api/preferences`, {
    method: "GET",
    credentials: "include",
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load preferences."),
      response.status,
    );
  }
  return (await response.json()) as PreferenceRecord;
}

export async function updatePreferences(
  payload: PreferenceUpdatePayload,
): Promise<PreferenceRecord> {
  const response = await fetch(`${API_BASE_URL}/api/preferences`, {
    method: "PUT",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to save preferences."),
      response.status,
    );
  }
  return (await response.json()) as PreferenceRecord;
}
