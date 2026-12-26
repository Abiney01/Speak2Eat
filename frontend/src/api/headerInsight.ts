/** Header insight API client. */

import { API_BASE_URL, ApiError, readErrorMessage } from "./client";

export type HeaderInsightCardKind = "fact" | "recommendation";

export interface HeaderInsightCardData {
  kind: HeaderInsightCardKind;
  badge: string;
  line1: string;
  line2: string;
  highlight: string;
}

export interface HeaderInsightResponse {
  time_slot: string;
  has_history: boolean;
  source: string;
  cards: HeaderInsightCardData[];
}

function parseCardData(raw: unknown): HeaderInsightCardData | null {
  if (typeof raw !== "object" || raw === null) return null;
  const r = raw as Record<string, unknown>;
  const kind = r.kind === "fact" || r.kind === "recommendation" ? r.kind : null;
  if (
    !kind ||
    typeof r.badge !== "string" ||
    typeof r.line1 !== "string" ||
    typeof r.line2 !== "string" ||
    typeof r.highlight !== "string"
  ) {
    return null;
  }
  return {
    kind,
    badge: r.badge,
    line1: r.line1,
    line2: r.line2,
    highlight: r.highlight,
  };
}

export function parseHeaderInsightResponse(raw: unknown): HeaderInsightResponse {
  if (typeof raw !== "object" || raw === null) {
    throw new Error("Invalid header insight response.");
  }
  const r = raw as Record<string, unknown>;
  if (
    typeof r.time_slot !== "string" ||
    typeof r.has_history !== "boolean" ||
    typeof r.source !== "string" ||
    !Array.isArray(r.cards)
  ) {
    throw new Error("Invalid header insight payload.");
  }
  const cards: HeaderInsightCardData[] = [];
  for (const item of r.cards) {
    const parsed = parseCardData(item);
    if (parsed) cards.push(parsed);
  }
  return {
    time_slot: r.time_slot,
    has_history: r.has_history,
    source: r.source,
    cards,
  };
}

export async function fetchHeaderInsight(): Promise<HeaderInsightResponse> {
  const response = await fetch(`${API_BASE_URL}/api/me/header-insight`, {
    method: "GET",
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load header insight."),
      response.status,
    );
  }
  return parseHeaderInsightResponse(await response.json());
}
