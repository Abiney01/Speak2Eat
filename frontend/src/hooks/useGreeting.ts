import { useEffect, useState } from "react";

export type GreetingPeriod = "morning" | "afternoon" | "evening";

interface Greeting {
  title: string;
  subtitle: string;
  period: GreetingPeriod;
}

const SUBTITLE = "Craving something delicious today?";

const istHourFormatter = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  hour12: false,
  timeZone: "Asia/Kolkata",
});

function getIstHour(date: Date): number {
  const hour = Number(istHourFormatter.format(date));
  return Number.isNaN(hour) ? date.getHours() : hour % 24;
}

export function getGreeting(
  name?: string | null,
  now: Date = new Date(),
): Greeting {
  const hour = getIstHour(now);
  const period: GreetingPeriod =
    hour >= 5 && hour < 12
      ? "morning"
      : hour >= 12 && hour < 17
        ? "afternoon"
        : "evening";

  const salutation =
    period === "morning"
      ? "Good morning"
      : period === "afternoon"
        ? "Good afternoon"
        : "Good evening";

  const firstName = name?.trim().split(/\s+/)[0] ?? "";
  const title = firstName ? `${salutation}, ${firstName}!` : `${salutation}!`;

  return { title, subtitle: SUBTITLE, period };
}

export function useGreeting(name?: string | null): Greeting {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = window.setInterval(() => {
      setNow(new Date());
    }, 60_000);
    return () => window.clearInterval(id);
  }, []);

  return getGreeting(name, now);
}
