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
import type { TranscriptEntry } from "../components/TranscriptList";
import { CURRENT_USER_QUERY_KEY } from "./useAuth";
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
      pub.track?.stop();
    }
    void room.disconnect();
  }
  if (audioContainer) {
    audioContainer.innerHTML = "";
  }
}

export function VoiceSessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();

  const [state, setState] = useState<VoiceState>("disconnected");
  const [error, setError] = useState<string | null>(null);
  const [entries, setEntries] = useState<TranscriptEntry[]>([]);
  const [room, setRoom] = useState<Room | null>(null);

  const isUnmountedRef = useRef(false);
  const isConnectingRef = useRef(false);
  const roomRef = useRef<Room | null>(null);
  const roomNameRef = useRef<string | null>(null);
  const audioContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    isUnmountedRef.current = false;
    const audioContainer = audioContainerRef.current;

    return () => {
      isUnmountedRef.current = true;
      isConnectingRef.current = false;
      if (roomNameRef.current) {
        void releaseLiveKitSession(roomNameRef.current);
        roomNameRef.current = null;
      }
      stopAndCleanupRoom(roomRef.current, audioContainer);
      roomRef.current = null;
    };
  }, []);

  const upsertTranscript = useCallback((entry: TranscriptEntry) => {
    if (isUnmountedRef.current) return;
    setEntries((prev) => {
      const idx = prev.findIndex((item) => item.id === entry.id);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = entry;
        return next;
      }
      return [...prev, entry];
    });
  }, []);

  const disconnect = useCallback(() => {
    isConnectingRef.current = false;
    if (roomNameRef.current) {
      void releaseLiveKitSession(roomNameRef.current);
      roomNameRef.current = null;
    }
    stopAndCleanupRoom(roomRef.current, audioContainerRef.current);
    roomRef.current = null;
    if (!isUnmountedRef.current) {
      setRoom(null);
      setState("disconnected");
    }
  }, []);

  const connect = useCallback(async () => {
    if (isConnectingRef.current || roomRef.current) {
      return;
    }

    isConnectingRef.current = true;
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
      const speaker: "You" | "Speak2Eat" =
        participant?.identity === nextRoom.localParticipant.identity
          ? "You"
          : "Speak2Eat";

      for (const seg of segments) {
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

    const onDisconnected = () => {
      isConnectingRef.current = false;
      if (roomNameRef.current) {
        void releaseLiveKitSession(roomNameRef.current);
        roomNameRef.current = null;
      }
      nextRoom.removeAllListeners();
      nextRoom.unregisterTextStreamHandler("lk.transcription");
      if (roomRef.current === nextRoom) {
        roomRef.current = null;
      }
      if (!isUnmountedRef.current) {
        setRoom(null);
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

        let accumulated = "";
        for await (const chunk of reader) {
          if (isUnmountedRef.current) return;
          accumulated += chunk;
          upsertTranscript({
            id: segmentId,
            speaker,
            text: accumulated,
            final: false,
          });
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
      const { token, url, room: allocatedRoom } = await fetchLiveKitToken();
      roomNameRef.current = allocatedRoom;
      if (isUnmountedRef.current) {
        void releaseLiveKitSession(allocatedRoom);
        roomNameRef.current = null;
        stopAndCleanupRoom(nextRoom, audioContainerRef.current);
        return;
      }

      await nextRoom.connect(url, token);
      if (isUnmountedRef.current) {
        stopAndCleanupRoom(nextRoom, audioContainerRef.current);
        return;
      }

      await nextRoom.localParticipant.setMicrophoneEnabled(true);
      if (isUnmountedRef.current) {
        stopAndCleanupRoom(nextRoom, audioContainerRef.current);
        return;
      }

      isConnectingRef.current = false;
      setRoom(nextRoom);
      setState("listening");
    } catch (err) {
      isConnectingRef.current = false;
      stopAndCleanupRoom(nextRoom, audioContainerRef.current);
      if (roomRef.current === nextRoom) {
        roomRef.current = null;
      }
      if (!isUnmountedRef.current) {
        if (err instanceof ApiError && err.status === 401) {
          setRoom(null);
          setState("disconnected");
          void queryClient.invalidateQueries({
            queryKey: CURRENT_USER_QUERY_KEY,
          });
          return;
        }
        setRoom(null);
        setState("error");
        setError(
          err instanceof Error ? err.message : "Failed to connect to LiveKit",
        );
      }
    }
  }, [queryClient, upsertTranscript]);

  const value = useMemo<VoiceSessionContextValue>(
    () => ({
      state,
      connect,
      disconnect,
      entries,
      error,
      room,
    }),
    [state, connect, disconnect, entries, error, room],
  );

  return (
    <VoiceSessionContext.Provider value={value}>
      {children}
      <div ref={audioContainerRef} className="hidden" />
    </VoiceSessionContext.Provider>
  );
}
