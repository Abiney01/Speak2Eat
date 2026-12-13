import { useEffect, useState } from "react";
import { API_BASE_URL } from "../api/client";

export type OnlineStatus = "online" | "reconnecting" | "offline";

export function useOnlineStatus(): OnlineStatus {
  const [status, setStatus] = useState<OnlineStatus>(() =>
    typeof navigator !== "undefined" && !navigator.onLine
      ? "offline"
      : "online",
  );

  useEffect(() => {
    let active = true;
    let controller: AbortController | null = null;

    async function probeHealth() {
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        if (active) setStatus("offline");
        return;
      }
      if (typeof fetch !== "function") return;

      controller?.abort();
      controller = new AbortController();
      try {
        const res = await fetch(`${API_BASE_URL}/health`, {
          method: "GET",
          signal: controller.signal,
        });
        if (!active) return;
        setStatus(res.ok ? "online" : "reconnecting");
      } catch (err) {
        if (!active) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setStatus(
          typeof navigator !== "undefined" && !navigator.onLine
            ? "offline"
            : "reconnecting",
        );
      }
    }

    const handleOffline = () => {
      controller?.abort();
      setStatus("offline");
    };

    const handleOnline = () => {
      setStatus("reconnecting");
      void probeHealth();
    };

    window.addEventListener("offline", handleOffline);
    window.addEventListener("online", handleOnline);
    void probeHealth();

    return () => {
      active = false;
      controller?.abort();
      window.removeEventListener("offline", handleOffline);
      window.removeEventListener("online", handleOnline);
    };
  }, []);

  return status;
}
