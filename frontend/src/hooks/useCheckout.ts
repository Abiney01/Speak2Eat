import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { RoomEvent, type Participant, type Room } from "livekit-client";
import { decodeJsonPayload, isAgentParticipant } from "./livekitData";
import { HEADER_INSIGHT_QUERY_KEY } from "./useHeaderInsight";
import { ORDERS_QUERY_KEY } from "./useOrders";
import { VoiceSessionContext } from "./useVoiceSession";

export const TOPIC_CHECKOUT = "s2e.checkout";
export const TOPIC_CONFIRM = "s2e.confirm";
export const TOPIC_CANCEL = "s2e.cancel";
export const TOPIC_ORDER_RESULT = "s2e.order_result";
export const TOPIC_REMOVE_ITEM = "s2e.remove_item";
const TOPIC_REQUEST_CHECKOUT = "s2e.request_checkout";

export interface CartConflict {
  item_id: string;
  name: string;
  reason: string;
}

export interface CheckoutPayload {
  confirm_token: string;
  session_id: string;
  expires_at: number; // Unix epoch ms
  summary_hash: string;
  summary_text: string;
}

export interface OrderResultPayload {
  status:
    | "ordering_disabled"
    | "rejected"
    | "cancelled"
    | "placed"
    | "cart_changed"
    | "timeout"
    | "failed"
    | string;
  message: string;
  order_ref: string | null;
  history_saved?: boolean;
  conflicts?: CartConflict[];
}

function isValidCheckoutPayload(value: unknown): value is CheckoutPayload {
  if (typeof value !== "object" || value === null) return false;
  const r = value as Record<string, unknown>;
  return (
    typeof r.confirm_token === "string" &&
    r.confirm_token.length > 0 &&
    typeof r.session_id === "string" &&
    typeof r.expires_at === "number" &&
    Number.isFinite(r.expires_at) &&
    typeof r.summary_hash === "string" &&
    typeof r.summary_text === "string"
  );
}

function parseOrderResult(value: unknown): OrderResultPayload | null {
  if (typeof value !== "object" || value === null) return null;
  const r = value as Record<string, unknown>;
  if (
    typeof r.status !== "string" ||
    typeof r.message !== "string" ||
    (r.order_ref !== null && typeof r.order_ref !== "string")
  ) {
    return null;
  }
  const parsedConflicts: CartConflict[] = [];
  if (Array.isArray(r.conflicts)) {
    for (const c of r.conflicts) {
      if (typeof c === "object" && c !== null) {
        const cr = c as Record<string, unknown>;
        if (
          typeof cr.item_id === "string" &&
          typeof cr.name === "string" &&
          typeof cr.reason === "string"
        ) {
          parsedConflicts.push({
            item_id: cr.item_id,
            name: cr.name,
            reason: cr.reason,
          });
        }
      }
    }
  }
  return {
    status: r.status,
    message: r.message,
    order_ref: r.order_ref,
    ...(typeof r.history_saved === "boolean" ? { history_saved: r.history_saved } : {}),
    ...(parsedConflicts.length > 0 ? { conflicts: parsedConflicts } : {}),
  };
}

export function isValidOrderResult(value: unknown): value is OrderResultPayload {
  return parseOrderResult(value) !== null;
}

function resolveAgentIdentity(room: Room | null, fallbackIdentity: string | null): string | null {
  if (fallbackIdentity) return fallbackIdentity;
  if (!room?.remoteParticipants) return null;
  for (const participant of room.remoteParticipants.values()) {
    if (isAgentParticipant(participant, room.localParticipant?.identity)) {
      return participant.identity;
    }
  }
  return null;
}

const encoder = new TextEncoder();

interface UseCheckoutResult {
  checkout: CheckoutPayload | null;
  orderResult: OrderResultPayload | null;
  isSending: boolean;
  requestCheckout: () => Promise<boolean>;
  sendConfirm: () => Promise<boolean>;
  sendCancel: () => Promise<boolean>;
  removeItem: (itemId: string) => Promise<boolean>;
  clearCheckout: () => void;
}

export function useCheckout(roomOverride?: Room | null): UseCheckoutResult {
  const sessionCtx = useContext(VoiceSessionContext);
  const queryClient = useContext(QueryClientContext);
  const room = roomOverride !== undefined ? roomOverride : (sessionCtx?.room ?? null);

  const [checkout, setCheckout] = useState<CheckoutPayload | null>(null);
  const [orderResult, setOrderResult] = useState<OrderResultPayload | null>(null);
  const [isSending, setIsSending] = useState(false);
  const agentIdentityRef = useRef<string | null>(null);

  useEffect(() => {
    agentIdentityRef.current = null;
    if (!room) return;

    const handleData = (
      payload: Uint8Array,
      participant?: Participant,
      _kind?: unknown,
      topic?: string,
    ) => {
      if (!isAgentParticipant(participant, room.localParticipant?.identity)) {
        return;
      }
      if (participant?.identity) {
        agentIdentityRef.current = participant.identity;
      }

      if (topic === TOPIC_CHECKOUT) {
        const parsed = decodeJsonPayload(payload);
        if (!isValidCheckoutPayload(parsed)) return;
        setCheckout(parsed);
        setOrderResult(null);
        setIsSending(false);
        return;
      }

      if (topic === TOPIC_ORDER_RESULT) {
        const parsed = parseOrderResult(decodeJsonPayload(payload));
        if (!parsed) return;
        setOrderResult(parsed);
        setIsSending(false);
        if (parsed.status === "placed") {
          setCheckout(null);
          if (queryClient) {
            void queryClient.invalidateQueries({ queryKey: ORDERS_QUERY_KEY });
            void queryClient.invalidateQueries({
              queryKey: HEADER_INSIGHT_QUERY_KEY,
            });
          }
        }
      }
    };

    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [room]);

  const requestCheckout = useCallback(async (): Promise<boolean> => {
    if (!room) return false;
    const targetIdentity = resolveAgentIdentity(room, agentIdentityRef.current);
    if (!targetIdentity) return false;

    try {
      const data = encoder.encode(JSON.stringify({ type: "request_checkout" }));
      await room.localParticipant.publishData(data, {
        reliable: true,
        destinationIdentities: [targetIdentity],
        topic: TOPIC_REQUEST_CHECKOUT,
      });
      return true;
    } catch {
      return false;
    }
  }, [room]);

  const sendConfirm = useCallback(async (): Promise<boolean> => {
    if (!room || !checkout) return false;
    const targetIdentity = resolveAgentIdentity(room, agentIdentityRef.current);
    if (!targetIdentity) return false;

    setIsSending(true);
    try {
      const data = encoder.encode(
        JSON.stringify({
          type: "confirm",
          confirm_token: checkout.confirm_token,
          session_id: checkout.session_id,
        }),
      );
      await room.localParticipant.publishData(data, {
        reliable: true,
        destinationIdentities: [targetIdentity],
        topic: TOPIC_CONFIRM,
      });
      return true;
    } catch {
      setIsSending(false);
      return false;
    }
  }, [room, checkout]);

  const sendCancel = useCallback(async (): Promise<boolean> => {
    if (!room || !checkout) return false;
    const targetIdentity = resolveAgentIdentity(room, agentIdentityRef.current);
    if (!targetIdentity) return false;

    setIsSending(true);
    try {
      const data = encoder.encode(
        JSON.stringify({
          type: "cancel",
          session_id: checkout.session_id,
        }),
      );
      await room.localParticipant.publishData(data, {
        reliable: true,
        destinationIdentities: [targetIdentity],
        topic: TOPIC_CANCEL,
      });
      setCheckout(null);
      setIsSending(false);
      return true;
    } catch {
      setIsSending(false);
      return false;
    }
  }, [room, checkout]);

  const removeItem = useCallback(
    async (itemId: string): Promise<boolean> => {
      if (!room || !itemId.trim()) return false;
      const targetIdentity = resolveAgentIdentity(room, agentIdentityRef.current);
      if (!targetIdentity) return false;

      try {
        const data = encoder.encode(
          JSON.stringify({
            type: "remove_item",
            item_id: itemId.trim(),
          }),
        );
        await room.localParticipant.publishData(data, {
          reliable: true,
          destinationIdentities: [targetIdentity],
          topic: TOPIC_REMOVE_ITEM,
        });
        setOrderResult((prev) => {
          if (!prev?.conflicts) return prev;
          const remaining = prev.conflicts.filter((c) => c.item_id !== itemId.trim());
          return {
            ...prev,
            conflicts: remaining.length > 0 ? remaining : undefined,
          };
        });
        return true;
      } catch {
        return false;
      }
    },
    [room],
  );

  const clearCheckout = useCallback(() => {
    setCheckout(null);
    setOrderResult(null);
    setIsSending(false);
  }, []);

  return {
    checkout,
    orderResult,
    isSending,
    requestCheckout,
    sendConfirm,
    sendCancel,
    removeItem,
    clearCheckout,
  };
}
