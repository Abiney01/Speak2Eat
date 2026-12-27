import { useQueryClient } from "@tanstack/react-query";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  Participant,
  Room,
  RoomEvent,
  Track,
  type RemoteTrack,
  type TextStreamReader,
  type TranscriptionSegment,
} from "livekit-client";
import {
  ApiError,
  fetchLiveKitToken,
  releaseLiveKitSession,
} from "../api";
import type { VoiceState } from "../components/PlateIndicator";
import { useConversationStore } from "./conversationStore";
import {
  TOPIC_MODE,
  decodeJsonPayload,
  encodeJsonPayload,
  isAgentParticipant,
  resolveAgentIdentity,
  type ModeOutgoingPayload,
  type SessionMode,
} from "./livekitData";
import { CURRENT_USER_QUERY_KEY } from "./useAuth";
import { useChat } from "./useChat";
import {
  TOPIC_CHECKOUT,
  TOPIC_ORDER_RESULT,
  isValidOrderResult,
} from "./useCheckout";
import { ORDERS_QUERY_KEY } from "./useOrders";
import {
  VoiceSessionContext,
  type VoiceSessionContextValue,
} from "./useVoiceSession";

function stopAndCleanupRoom(
  room: Room | null,
  audioContainer: HTMLDivElement | null,
): void {
  if (room) {
    room.removeAllListeners();
    room.unregisterTextStreamHandler("lk.transcription");
    for (const pub of room.localParticipant.trackPublications.values()) {
      const track = pub.track;
      if (track && typeof track.stop === "function") {
        track.stop();
      }
    }
    void room.disconnect();
  }
  if (audioContainer) {
    audioContainer.innerHTML = "";
  }
}

export async function disableAndUnpublishMic(room: Room): Promise<void> {
  await room.localParticipant.setMicrophoneEnabled(false);
  for (const pub of room.localParticipant.trackPublications.values()) {
    if (pub.source === Track.Source.Microphone) {
      const track = pub.track;
      if (!track) continue;
      await room.localParticipant.unpublishTrack(track, true);
      if (typeof track.stop === "function") {
        track.stop();
      }
    }
  }
}

// TODO(follow-up): suppressPersistFailedSpeechRef matches text as a client-side workaround;
// the agent should mark the post-order persist-failure speech (e.g. via metadata/attribute) instead.
const PERSIST_FAILED_SPEECH =
  "Your order was placed, but I couldn't save it to your order history.";
const PERSIST_SPEECH_SUPPRESS_MS = 10_000;
const SEGMENT_STATES_MAX = 200;
const ORDER_REDIRECT_DELAY_MS = 2_000;
export function VoiceSessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();

  const [state, setState] = useState<VoiceState>("disconnected");
  const [mode, setMode] = useState<SessionMode>("voice");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [room, setRoom] = useState<Room | null>(null);

  const {
    entries,
    upsertEntry,
    updateEntryStatus,
    markLatestCheckoutReady,
    clear: clearConversation,
  } = useConversationStore();

  const isUnmountedRef = useRef(false);
  const isConnectingRef = useRef(false);
  const isSwitchingModeRef = useRef(false);
  const roomRef = useRef<Room | null>(null);
  const roomNameRef = useRef<string | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const modeRef = useRef<SessionMode>("voice");
  const audioContainerRef = useRef<HTMLDivElement | null>(null);
  const transcriptEpochRef = useRef(0);
  const segmentStatesRef = useRef<Map<string, "streaming" | "retired">>(new Map());
  const suppressPersistFailedSpeechRef = useRef(false);
  const suppressPersistTimerRef = useRef<number | null>(null);
  const orderRedirectTimerRef = useRef<number | null>(null);
  const orderRedirectFiredRef = useRef(false);
  const orderRedirectHandlerRef = useRef<((orderRef: string | null) => void) | null>(null);

  const cancelOrderRedirect = useCallback(() => {
    if (orderRedirectTimerRef.current !== null) {
      window.clearTimeout(orderRedirectTimerRef.current);
      orderRedirectTimerRef.current = null;
    }
  }, []);

  const registerOrderRedirectHandler = useCallback(
    (handler: (orderRef: string | null) => void) => {
      orderRedirectHandlerRef.current = handler;
      return () => {
        if (orderRedirectHandlerRef.current === handler) {
          orderRedirectHandlerRef.current = null;
        }
      };
    },
    [],
  );

  const clearPersistSpeechSuppression = useCallback(() => {
    suppressPersistFailedSpeechRef.current = false;
    if (suppressPersistTimerRef.current !== null) {
      window.clearTimeout(suppressPersistTimerRef.current);
      suppressPersistTimerRef.current = null;
    }
  }, []);

  const setSegmentState = useCallback(
    (id: string, nextState: "streaming" | "retired") => {
      const map = segmentStatesRef.current;
      if (!map.has(id) && map.size >= SEGMENT_STATES_MAX) {
        const oldestKey = map.keys().next().value;
        if (oldestKey !== undefined) {
          map.delete(oldestKey);
        }
      }
      map.set(id, nextState);
    },
    [],
  );

  const chat = useChat({
    room,
    sessionId,
    entries,
    upsertEntry,
    updateEntryStatus,
  });
  const resetChatRef = useRef(chat.resetChat);
  useEffect(() => {
    resetChatRef.current = chat.resetChat;
  }, [chat.resetChat]);

  useEffect(() => {
    isUnmountedRef.current = false;
    const audioContainer = audioContainerRef.current;

    return () => {
      isUnmountedRef.current = true;
      isConnectingRef.current = false;
      isSwitchingModeRef.current = false;
      clearPersistSpeechSuppression();
      cancelOrderRedirect();
      orderRedirectFiredRef.current = false;
      if (roomNameRef.current) {
        void releaseLiveKitSession(roomNameRef.current);
        roomNameRef.current = null;
      }
      stopAndCleanupRoom(roomRef.current, audioContainer);
      roomRef.current = null;
    };
  }, [cancelOrderRedirect, clearPersistSpeechSuppression]);

  const publishMode = useCallback(
    async (targetRoom: Room, targetSessionId: string, nextMode: SessionMode) => {
      const agentIdentity = resolveAgentIdentity(targetRoom);
      if (!agentIdentity) return false;
      const payload: ModeOutgoingPayload = {
        type: "mode",
        session_id: targetSessionId,
        mode: nextMode,
      };
      await targetRoom.localParticipant.publishData(encodeJsonPayload(payload), {
        reliable: true,
        destinationIdentities: [agentIdentity],
        topic: TOPIC_MODE,
      });
      return true;
    },
    [],
  );

  const upsertTranscript = useCallback(
    (entry: { id: string; speaker: "You" | "Speak2Eat"; text: string; final: boolean }) => {
      if (isUnmountedRef.current) return;
      upsertEntry({
        ...entry,
        source: "voice",
      });
    },
    [upsertEntry],
  );

  const disconnect = useCallback(() => {
    isConnectingRef.current = false;
    isSwitchingModeRef.current = false;
    if (roomNameRef.current) {
      void releaseLiveKitSession(roomNameRef.current);
      roomNameRef.current = null;
    }
    sessionIdRef.current = null;
    segmentStatesRef.current.clear();
    clearPersistSpeechSuppression();
    cancelOrderRedirect();
    orderRedirectFiredRef.current = false;
    clearConversation();
    resetChatRef.current();
    stopAndCleanupRoom(roomRef.current, audioContainerRef.current);
    roomRef.current = null;
    if (!isUnmountedRef.current) {
      setRoom(null);
      setSessionId(null);
      setState("disconnected");
    }
  }, [cancelOrderRedirect, clearConversation, clearPersistSpeechSuppression]);

  const connect = useCallback(
    async (initialMode: SessionMode = "voice") => {
      if (isConnectingRef.current || roomRef.current) {
        return;
      }

      isConnectingRef.current = true;
      segmentStatesRef.current.clear();
      clearPersistSpeechSuppression();
      cancelOrderRedirect();
      orderRedirectFiredRef.current = false;
      modeRef.current = initialMode;
      setMode(initialMode);
      setError(null);
      setState("connecting");

      const nextRoom = new Room();
      roomRef.current = nextRoom;

      const attachAudioTrack = (track: RemoteTrack) => {
        if (track.kind !== Track.Kind.Audio || !audioContainerRef.current) {
          return;
        }
        const element = track.attach();
        audioContainerRef.current.appendChild(element);
      };

      const detachAudioTrack = (track: RemoteTrack) => {
        if (track.kind !== Track.Kind.Audio) {
          return;
        }
        for (const el of track.detach()) {
          el.remove();
        }
      };

      const onTranscription = (
        segments: TranscriptionSegment[],
        participant?: Participant,
      ) => {
        if (isUnmountedRef.current || modeRef.current === "chat") {
          return;
        }
        const speaker: "You" | "Speak2Eat" =
          participant?.identity === nextRoom.localParticipant.identity
            ? "You"
            : "Speak2Eat";

        if (speaker === "You" && segments.length > 0) {
          clearPersistSpeechSuppression();
        }
        for (const seg of segments) {
          const segState = segmentStatesRef.current.get(seg.id);
          if (segState === "retired") {
            if (seg.final) {
              segmentStatesRef.current.delete(seg.id);
            }
            continue;
          }
          if (
            suppressPersistFailedSpeechRef.current &&
            speaker === "Speak2Eat" &&
            PERSIST_FAILED_SPEECH.toLowerCase().startsWith(
              seg.text.trim().toLowerCase(),
            )
          ) {
            if (seg.final) {
              clearPersistSpeechSuppression();
              segmentStatesRef.current.delete(seg.id);
            } else {
              setSegmentState(seg.id, "retired");
            }
            continue;
          }
          if (seg.final) {
            segmentStatesRef.current.delete(seg.id);
          } else {
            setSegmentState(seg.id, "streaming");
          }
          upsertTranscript({
            id: seg.id,
            speaker,
            text: seg.text,
            final: seg.final,
          });
        }
      };

      const onActiveSpeakersChanged = (speakers: Participant[]) => {
        if (isUnmountedRef.current || isConnectingRef.current) return;
        const agentSpeaking = speakers.some(
          (p) => p.identity !== nextRoom.localParticipant.identity,
        );
        if (agentSpeaking) {
          setState("speaking");
          return;
        }
        const agentThinking = Array.from(nextRoom.remoteParticipants.values()).some(
          (p) => p.attributes?.["lk.agent.state"] === "thinking",
        );
        setState(agentThinking ? "thinking" : "listening");
      };

      const onParticipantAttributesChanged = (
        _changed: Record<string, string>,
        participant: Participant,
      ) => {
        if (isUnmountedRef.current || isConnectingRef.current) return;
        if (participant.identity === nextRoom.localParticipant.identity) return;
        const agentState = participant.attributes?.["lk.agent.state"];
        if (agentState === "thinking") {
          setState("thinking");
        } else if (agentState === "speaking") {
          setState("speaking");
        } else if (agentState === "listening") {
          setState("listening");
        }
      };

      const onParticipantConnected = (participant: Participant) => {
        if (isUnmountedRef.current) return;
        if (
          sessionIdRef.current &&
          isAgentParticipant(participant, nextRoom.localParticipant.identity)
        ) {
          void publishMode(nextRoom, sessionIdRef.current, modeRef.current);
        }
      };

      const onDataReceived = (
        payload: Uint8Array,
        participant?: Participant,
        _kind?: unknown,
        topic?: string,
      ) => {
        if (isUnmountedRef.current) return;
        if (!isAgentParticipant(participant, nextRoom.localParticipant.identity)) {
          return;
        }
        if (topic === TOPIC_CHECKOUT && modeRef.current === "chat") {
          markLatestCheckoutReady();
          return;
        }
        if (topic === TOPIC_ORDER_RESULT) {
          const parsed = decodeJsonPayload(payload);
          if (isValidOrderResult(parsed)) {
            if (parsed.status === "placed") {
              transcriptEpochRef.current += 1;
              clearPersistSpeechSuppression();
              if (parsed.history_saved === false) {
                suppressPersistFailedSpeechRef.current = true;
                suppressPersistTimerRef.current = window.setTimeout(() => {
                  suppressPersistFailedSpeechRef.current = false;
                  suppressPersistTimerRef.current = null;
                }, PERSIST_SPEECH_SUPPRESS_MS);
              }
              for (const [id, segState] of segmentStatesRef.current) {
                if (segState === "streaming") {
                  setSegmentState(id, "retired");
                } else {
                  segmentStatesRef.current.delete(id);
                }
              }
              clearConversation();
              resetChatRef.current();
              void queryClient.invalidateQueries({ queryKey: ORDERS_QUERY_KEY });
              cancelOrderRedirect();
              orderRedirectFiredRef.current = false;
              orderRedirectTimerRef.current = window.setTimeout(() => {
                orderRedirectTimerRef.current = null;
                if (orderRedirectFiredRef.current || isUnmountedRef.current) return;
                orderRedirectFiredRef.current = true;
                if (orderRedirectHandlerRef.current) {
                  orderRedirectHandlerRef.current(parsed.order_ref);
                } else {
                  console.warn("Order redirect skipped: no handler registered.");
                }
              }, ORDER_REDIRECT_DELAY_MS);
            } else {
              cancelOrderRedirect();
            }
          }
        }
      };

      const onDisconnected = () => {
        isConnectingRef.current = false;
        isSwitchingModeRef.current = false;
        if (roomNameRef.current) {
          void releaseLiveKitSession(roomNameRef.current);
          roomNameRef.current = null;
        }
        sessionIdRef.current = null;
        segmentStatesRef.current.clear();
        clearPersistSpeechSuppression();
        cancelOrderRedirect();
        orderRedirectFiredRef.current = false;
        clearConversation();
        resetChatRef.current();
        nextRoom.removeAllListeners();
        nextRoom.unregisterTextStreamHandler("lk.transcription");
        if (roomRef.current === nextRoom) {
          roomRef.current = null;
        }
        if (!isUnmountedRef.current) {
          setRoom(null);
          setSessionId(null);
          setState("disconnected");
        }
      };

      nextRoom.on(RoomEvent.TrackSubscribed, attachAudioTrack);
      nextRoom.on(RoomEvent.TrackUnsubscribed, detachAudioTrack);
      nextRoom.on(RoomEvent.TranscriptionReceived, onTranscription);
      nextRoom.on(RoomEvent.ActiveSpeakersChanged, onActiveSpeakersChanged);
      nextRoom.on(
        RoomEvent.ParticipantAttributesChanged,
        onParticipantAttributesChanged,
      );
      nextRoom.on(RoomEvent.ParticipantConnected, onParticipantConnected);
      nextRoom.on(RoomEvent.DataReceived, onDataReceived);
      nextRoom.on(RoomEvent.Disconnected, onDisconnected);

      nextRoom.registerTextStreamHandler(
        "lk.transcription",
        async (reader: TextStreamReader, participantInfo) => {
          const segmentId =
            reader.info.attributes?.["lk.segment_id"] ?? reader.info.id;
          const speaker: "You" | "Speak2Eat" =
            participantInfo.identity === nextRoom.localParticipant.identity
              ? "You"
              : "Speak2Eat";

          if (speaker === "You") {
            clearPersistSpeechSuppression();
          }
          const streamEpoch = transcriptEpochRef.current;
          let accumulated = "";
          let matchingPersistSpeech =
            suppressPersistFailedSpeechRef.current && speaker === "Speak2Eat";
          for await (const chunk of reader) {
            if (isUnmountedRef.current || streamEpoch !== transcriptEpochRef.current) return;
            if (modeRef.current === "chat") continue;
            accumulated += chunk;
            if (matchingPersistSpeech) {
              if (
                PERSIST_FAILED_SPEECH.toLowerCase().startsWith(
                  accumulated.trim().toLowerCase(),
                )
              ) {
                continue;
              }
              matchingPersistSpeech = false;
              clearPersistSpeechSuppression();
            }
            upsertTranscript({
              id: segmentId,
              speaker,
              text: accumulated,
              final: false,
            });
          }

          if (isUnmountedRef.current || streamEpoch !== transcriptEpochRef.current) return;
          if (modeRef.current === "chat") return;
          if (
            matchingPersistSpeech &&
            PERSIST_FAILED_SPEECH.toLowerCase().startsWith(
              accumulated.trim().toLowerCase(),
            )
          ) {
            clearPersistSpeechSuppression();
            return;
          }
          upsertTranscript({
            id: segmentId,
            speaker,
            text: accumulated,
            final: true,
          });
        },
      );

      try {
        const {
          token,
          url,
          room: allocatedRoom,
          session_id: allocatedSessionId,
        } = await fetchLiveKitToken();
        const resolvedSessionId = allocatedSessionId ?? allocatedRoom;
        roomNameRef.current = allocatedRoom;
        sessionIdRef.current = resolvedSessionId;

        if (isUnmountedRef.current) {
          void releaseLiveKitSession(allocatedRoom);
          roomNameRef.current = null;
          sessionIdRef.current = null;
          stopAndCleanupRoom(nextRoom, audioContainerRef.current);
          return;
        }

        await nextRoom.connect(url, token);
        if (isUnmountedRef.current) {
          stopAndCleanupRoom(nextRoom, audioContainerRef.current);
          return;
        }

        if (initialMode === "voice") {
          await nextRoom.localParticipant.setMicrophoneEnabled(true);
          if (isUnmountedRef.current) {
            stopAndCleanupRoom(nextRoom, audioContainerRef.current);
            return;
          }
        }

        isConnectingRef.current = false;
        setSessionId(resolvedSessionId);
        setRoom(nextRoom);
        setState("listening");
        void publishMode(nextRoom, resolvedSessionId, initialMode);
      } catch (err) {
        isConnectingRef.current = false;
        sessionIdRef.current = null;
        stopAndCleanupRoom(nextRoom, audioContainerRef.current);
        if (roomRef.current === nextRoom) {
          roomRef.current = null;
        }
        if (!isUnmountedRef.current) {
          if (err instanceof ApiError && err.status === 401) {
            setRoom(null);
            setSessionId(null);
            setState("disconnected");
            void queryClient.invalidateQueries({
              queryKey: CURRENT_USER_QUERY_KEY,
            });
            return;
          }
          setRoom(null);
          setSessionId(null);
          setState("error");
          setError(
            err instanceof Error ? err.message : "Failed to connect to LiveKit",
          );
        }
      }
    },
    [
      cancelOrderRedirect,
      clearConversation,
      clearPersistSpeechSuppression,
      markLatestCheckoutReady,
      publishMode,
      queryClient,
      setSegmentState,
      upsertTranscript,
    ],
  );

  const switchMode = useCallback(
    async (nextMode: SessionMode) => {
      const activeRoom = roomRef.current;
      const activeSessionId = sessionIdRef.current;
      if (
        isSwitchingModeRef.current ||
        !activeRoom ||
        !activeSessionId ||
        modeRef.current === nextMode
      ) {
        return;
      }

      isSwitchingModeRef.current = true;
      setError(null);

      try {
        if (nextMode === "chat") {
          await disableAndUnpublishMic(activeRoom);
        } else {
          await activeRoom.localParticipant.setMicrophoneEnabled(true);
        }
        if (isUnmountedRef.current) return;
        modeRef.current = nextMode;
        setMode(nextMode);
        await publishMode(activeRoom, activeSessionId, nextMode);
      } catch (err) {
        if (!isUnmountedRef.current) {
          setError(
            err instanceof Error
              ? err.message
              : "Could not switch session mode.",
          );
        }
      } finally {
        isSwitchingModeRef.current = false;
      }
    },
    [publishMode],
  );

  const value = useMemo<VoiceSessionContextValue>(
    () => ({
      state,
      mode,
      sessionId,
      connect,
      disconnect,
      switchMode,
      entries,
      error,
      room,
      isSending: chat.isSending,
      isThinking: chat.isThinking,
      isWaitingForAgent: chat.isWaitingForAgent,
      failedMessageId: chat.failedMessageId,
      chatError: chat.error,
      sendMessage: chat.sendMessage,
      retryMessage: chat.retryMessage,
      cancelOrderRedirect,
      registerOrderRedirectHandler,
    }),
    [
      state,
      mode,
      sessionId,
      connect,
      disconnect,
      switchMode,
      entries,
      error,
      room,
      chat.isSending,
      chat.isThinking,
      chat.isWaitingForAgent,
      chat.failedMessageId,
      chat.error,
      chat.sendMessage,
      chat.retryMessage,
      cancelOrderRedirect,
      registerOrderRedirectHandler,
    ],
  );

  return (
    <VoiceSessionContext.Provider value={value}>
      {children}
      <div ref={audioContainerRef} className="hidden" />
    </VoiceSessionContext.Provider>
  );
}
