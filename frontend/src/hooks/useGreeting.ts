import { useEffect, useState } from "react";

export interface Greeting {
  title: string;
  subtitle: string;
}

const SUBTITLE = "Craving something delicious today?";

export function getGreeting(
  name?: string | null,
  now: Date = new Date(),
): Greeting {
  const hour = now.getHours();
  const salutation =
    hour < 12
      ? "Good morning"
      : hour < 17
        ? "Good afternoon"
        : "Good evening";

  const firstName = name?.trim().split(/\s+/)[0] ?? "";
  const title = firstName ? `${salutation}, ${firstName}!` : `${salutation}!`;

  return { title, subtitle: SUBTITLE };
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
