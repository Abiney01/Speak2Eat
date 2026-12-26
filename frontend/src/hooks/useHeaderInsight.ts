import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchHeaderInsight, type HeaderInsightResponse } from "../api";

export const HEADER_INSIGHT_QUERY_KEY = ["header-insight"] as const;

export type HeaderInsightTimeSlot =
  | "morning"
  | "afternoon"
  | "evening_snack"
  | "night";

const istHourFormatter = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  hour12: false,
  timeZone: "Asia/Kolkata",
});

export function getIstTimeSlot(date: Date = new Date()): HeaderInsightTimeSlot {
  const rawHour = Number(istHourFormatter.format(date));
  const hour = Number.isNaN(rawHour) ? date.getHours() : rawHour % 24;
  if (hour >= 5 && hour < 11) return "morning";
  if (hour >= 11 && hour < 16) return "afternoon";
  if (hour >= 16 && hour < 19) return "evening_snack";
  return "night";
}

export function useHeaderInsight(
  userId: string | null | undefined,
  enabled = true,
) {
  const [slot, setSlot] = useState<HeaderInsightTimeSlot>(() =>
    getIstTimeSlot(),
  );

  useEffect(() => {
    const id = window.setInterval(() => {
      const next = getIstTimeSlot();
      setSlot((prev) => (prev === next ? prev : next));
    }, 60_000);
    return () => window.clearInterval(id);
  }, []);

  return useQuery<HeaderInsightResponse>({
    queryKey: [...HEADER_INSIGHT_QUERY_KEY, userId ?? "anon", slot],
    queryFn: fetchHeaderInsight,
    enabled: Boolean(userId) && enabled,
    staleTime: 5 * 60_000,
    retry: 1,
  });
}
