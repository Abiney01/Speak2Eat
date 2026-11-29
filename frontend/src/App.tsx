import { useCallback, useEffect, useRef, useState } from "react";
import {
  Participant,
  Room,
  RoomEvent,
  Track,
  type RemoteTrack,
  type TextStreamReader,
  type TranscriptionSegment,
} from "livekit-client";
import { fetchLiveKitToken } from "./api";
import {
  PlateIndicator,
  type VoiceState,
} from "./components/PlateIndicator";
import {
  TranscriptList,
  type TranscriptEntry,
} from "./components/TranscriptList";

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

export function App() {
  const [voiceState, setVoiceState] = useState<VoiceState>("disconnected");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);

  const isUnmountedRef = useRef(false);
  const isConnectingRef = useRef(false);
  const roomRef = useRef<Room | null>(null);
  const audioContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    isUnmountedRef.current = false;
    const audioContainer = audioContainerRef.current;
    return () => {
      isUnmountedRef.current = true;
      isConnectingRef.current = false;
      stopAndCleanupRoom(roomRef.current, audioContainer);
      roomRef.current = null;
    };
  }, []);

  const upsertTranscript = useCallback((entry: TranscriptEntry) => {
    if (isUnmountedRef.current) return;
    setTranscript((prev) => {
      const idx = prev.findIndex((item) => item.id === entry.id);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = entry;
        return next;
      }
      return [...prev, entry];
    });
  }, []);

  const handleDisconnect = useCallback(() => {
    isConnectingRef.current = false;
    stopAndCleanupRoom(roomRef.current, audioContainerRef.current);
    roomRef.current = null;
    if (!isUnmountedRef.current) {
      setVoiceState("disconnected");
    }
  }, []);

  const handleConnect = useCallback(async () => {
    if (isConnectingRef.current || roomRef.current) {
      return;
    }

    isConnectingRef.current = true;
    setErrorMessage(null);
    setVoiceState("connecting");

    const room = new Room();
    roomRef.current = room;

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
        participant?.identity === room.localParticipant.identity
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
        (p) => p.identity !== room.localParticipant.identity,
      );
      setVoiceState(agentSpeaking ? "speaking" : "listening");
    };

    const onDisconnected = () => {
      isConnectingRef.current = false;
      room.removeAllListeners();
      room.unregisterTextStreamHandler("lk.transcription");
      if (roomRef.current === room) {
        roomRef.current = null;
      }
      if (!isUnmountedRef.current) {
        setVoiceState("disconnected");
      }
    };

    room.on(RoomEvent.TrackSubscribed, attachAudioTrack);
    room.on(RoomEvent.TrackUnsubscribed, detachAudioTrack);
    room.on(RoomEvent.TranscriptionReceived, onTranscription);
    room.on(RoomEvent.ActiveSpeakersChanged, onActiveSpeakersChanged);
    room.on(RoomEvent.Disconnected, onDisconnected);

    room.registerTextStreamHandler(
      "lk.transcription",
      async (reader: TextStreamReader, participantInfo) => {
        const segmentId =
          reader.info.attributes?.["lk.segment_id"] ?? reader.info.id;
        const speaker: "You" | "Speak2Eat" =
          participantInfo.identity === room.localParticipant.identity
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
      const { token, url } = await fetchLiveKitToken();
      if (isUnmountedRef.current) {
        stopAndCleanupRoom(room, audioContainerRef.current);
        return;
      }

      await room.connect(url, token);
      if (isUnmountedRef.current) {
        stopAndCleanupRoom(room, audioContainerRef.current);
        return;
      }

      await room.localParticipant.setMicrophoneEnabled(true);
      if (isUnmountedRef.current) {
        stopAndCleanupRoom(room, audioContainerRef.current);
        return;
      }

      isConnectingRef.current = false;
      setVoiceState("listening");
    } catch (err) {
      isConnectingRef.current = false;
      stopAndCleanupRoom(room, audioContainerRef.current);
      if (roomRef.current === room) {
        roomRef.current = null;
      }
      if (!isUnmountedRef.current) {
        setVoiceState("error");
        setErrorMessage(
          err instanceof Error ? err.message : "Failed to connect to LiveKit",
        );
      }
    }
  }, [upsertTranscript]);

  const isActive = voiceState === "listening" || voiceState === "speaking";
  const isConnecting = voiceState === "connecting";

  return (
    <div className="min-h-screen bg-bg text-ink">
      <div className="bg-alert-soft px-4 py-2 text-center text-sm text-alert">
        Practice mode. Orders are not sent to Swiggy.
      </div>

      <main className="mx-auto flex max-w-[1120px] flex-col gap-8 px-4 py-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-8">
        <header className="flex items-baseline justify-between">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Speak2Eat
          </h1>
          <span className="text-sm text-ink-soft">Voice preview</span>
        </header>

        <div className="flex flex-col items-center gap-6 py-4">
          <PlateIndicator state={voiceState} />

          <div className="flex flex-col items-center gap-3">
            {!isActive ? (
              <button
                type="button"
                onClick={() => void handleConnect()}
                disabled={isConnecting}
                className="min-h-14 rounded-full bg-go px-8 text-base font-medium text-go-ink transition-opacity duration-150 ease-out hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:opacity-50"
              >
                {isConnecting ? "Connecting" : "Start voice session"}
              </button>
            ) : (
              <button
                type="button"
                onClick={handleDisconnect}
                className="min-h-14 rounded-full border border-line bg-surface px-8 text-base font-medium text-ink transition-colors duration-150 ease-out hover:border-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
              >
                End session
              </button>
            )}

            <p className="max-w-md text-center text-sm text-ink-soft">
              Your voice is sent to OpenAI to turn it into text. It is not
              stored by Speak2Eat.
            </p>
          </div>

          {errorMessage && (
            <p
              role="alert"
              className="rounded-xl bg-alert-soft px-4 py-3 text-sm text-alert"
            >
              {errorMessage}
            </p>
          )}
        </div>

        <TranscriptList entries={transcript} />

        <div ref={audioContainerRef} className="hidden" />
      </main>
    </div>
  );
}

export default App;
