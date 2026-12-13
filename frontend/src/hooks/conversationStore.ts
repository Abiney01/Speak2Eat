import { useCallback, useState } from "react";

export type ConversationSource = "voice" | "chat";
export type MessageDeliveryStatus = "sending" | "sent" | "failed";

export interface ConversationEntry {
  id: string;
  speaker: "You" | "Speak2Eat";
  text: string;
  final: boolean;
  source?: ConversationSource;
  status?: MessageDeliveryStatus;
  inReplyTo?: string;
  checkoutReady?: boolean;
}

export interface ConversationStore {
  entries: ConversationEntry[];
  upsertEntry: (entry: ConversationEntry) => void;
  updateEntryStatus: (id: string, status: MessageDeliveryStatus) => void;
  markLatestCheckoutReady: () => void;
  clear: () => void;
}

export function upsertConversationEntry(
  prev: ConversationEntry[],
  entry: ConversationEntry,
): ConversationEntry[] {
  const idx = prev.findIndex((item) => item.id === entry.id);
  if (idx >= 0) {
    const existing = prev[idx];
    if (
      existing.final &&
      existing.source === "chat" &&
      entry.source === "chat" &&
      existing.text === entry.text
    ) {
      return prev;
    }
    const next = [...prev];
    next[idx] = { ...existing, ...entry };
    return next;
  }
  return [...prev, entry];
}

export function useConversationStore(): ConversationStore {
  const [entries, setEntries] = useState<ConversationEntry[]>([]);

  const upsertEntry = useCallback((entry: ConversationEntry) => {
    setEntries((prev) => upsertConversationEntry(prev, entry));
  }, []);

  const updateEntryStatus = useCallback(
    (id: string, status: MessageDeliveryStatus) => {
      setEntries((prev) => {
        const idx = prev.findIndex((item) => item.id === id);
        if (idx < 0) return prev;
        const next = [...prev];
        next[idx] = { ...next[idx], status };
        return next;
      });
    },
    [],
  );

  const markLatestCheckoutReady = useCallback(() => {
    setEntries((prev) => {
      for (let i = prev.length - 1; i >= 0; i -= 1) {
        if (prev[i].speaker === "Speak2Eat") {
          const next = [...prev];
          next[i] = { ...next[i], checkoutReady: true };
          return next;
        }
      }
      return prev;
    });
  }, []);

  const clear = useCallback(() => {
    setEntries([]);
  }, []);

  return {
    entries,
    upsertEntry,
    updateEntryStatus,
    markLatestCheckoutReady,
    clear,
  };
}
