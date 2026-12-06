/** Food delivery operator connection API calls. */

import {
  API_BASE_URL,
  ApiError,
  JSON_CSRF_HEADERS,
  readErrorMessage,
} from "./client";

export type OperatorProvider = "SWIGGY" | "ZOMATO";

export interface OperatorStatus {
  provider: OperatorProvider;
  label: string;
  connected: boolean;
  mode: string;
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
