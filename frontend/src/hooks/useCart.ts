import { useContext, useEffect, useRef, useState } from "react";
import { RoomEvent, type Participant, type Room } from "livekit-client";
import { decodeJsonPayload, isAgentParticipant } from "./livekitData";
import { isValidOrderResult, TOPIC_ORDER_RESULT } from "./useCheckout";
import { VoiceSessionContext } from "./useVoiceSession";

export const TOPIC_CART = "s2e.cart";

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

export function formatInr(rupees: number): string {
  return inrFormatter.format(rupees);
}

export function paiseToRupees(paise: number): number {
  return Math.round(paise / 100);
}

export interface CartItem {
  id: string;
  name: string;
  qty: number;
  price: number;
}

export interface CartState {
  version: number;
  provider: string;
  items: CartItem[];
  subtotal: number;
  fees: number;
  total: number;
  summary_hash: string;
  changed_since_heard: boolean;
}

function isValidCartPayload(value: unknown): value is CartState {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.version === "number" &&
    Number.isInteger(record.version) &&
    typeof record.provider === "string" &&
    Array.isArray(record.items) &&
    typeof record.subtotal === "number" &&
    typeof record.fees === "number" &&
    typeof record.total === "number" &&
    typeof record.summary_hash === "string" &&
    typeof record.changed_since_heard === "boolean"
  );
}

export function useCart(roomOverride?: Room | null): CartState | null {
  const sessionCtx = useContext(VoiceSessionContext);
  const room = roomOverride !== undefined ? roomOverride : (sessionCtx?.room ?? null);

  const [cart, setCart] = useState<CartState | null>(null);
  const latestVersionRef = useRef(0);

  useEffect(() => {
    latestVersionRef.current = 0;
    setCart(null);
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
      if (topic === TOPIC_ORDER_RESULT) {
        const parsed = decodeJsonPayload(payload);
        if (isValidOrderResult(parsed) && parsed.status === "placed") {
          setCart(null);
        }
        return;
      }
      if (topic !== TOPIC_CART) return;
      const parsed = decodeJsonPayload(payload);
      if (!isValidCartPayload(parsed)) return;
      if (parsed.version <= latestVersionRef.current) return;

      latestVersionRef.current = parsed.version;
      setCart(parsed);
    };

    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [room]);

  return cart;
}
