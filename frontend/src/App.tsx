import { useCallback, useEffect, useRef, useState } from "react";
import {
  Participant,
  Room,
  RoomEvent,
  Track,
  type RemoteTrack,
  type TranscriptionSegment,
} from "livekit-client";
import { fetchLiveKitToken } from "./api";

type ConnectionStatus = "disconnected" | "connecting" | "connected" | "error";

interface TranscriptEntry {
  id: string;
  speaker: "You" | "Agent";
  text: string;
  final: boolean;
}

function stopAndCleanupRoom(
  room: Room | null,
  audioContainer: HTMLDivElement | null,
): void {
  if (room) {
    room.removeAllListeners();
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
  const [status, setStatus] = useState<ConnectionStatus>("disconnected");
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

  const handleDisconnect = useCallback(() => {
    isConnectingRef.current = false;
    stopAndCleanupRoom(roomRef.current, audioContainerRef.current);
    roomRef.current = null;
    if (!isUnmountedRef.current) {
      setStatus("disconnected");
    }
  }, []);

  const handleConnect = useCallback(async () => {
    if (isConnectingRef.current || roomRef.current) {
      return;
    }

    isConnectingRef.current = true;
    setErrorMessage(null);
    setStatus("connecting");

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
      if (isUnmountedRef.current) return;
      const speaker: "You" | "Agent" =
        participant?.identity === room.localParticipant.identity
          ? "You"
          : "Agent";

      setTranscript((prev) => {
        const next = [...prev];
        for (const seg of segments) {
          const idx = next.findIndex((item) => item.id === seg.id);
          const entry: TranscriptEntry = {
            id: seg.id,
            speaker,
            text: seg.text,
            final: seg.final,
          };
          if (idx >= 0) {
            next[idx] = entry;
          } else {
            next.push(entry);
          }
        }
        return next;
      });
    };

    const onDisconnected = () => {
      isConnectingRef.current = false;
      room.removeAllListeners();
      if (roomRef.current === room) {
        roomRef.current = null;
      }
      if (!isUnmountedRef.current) {
        setStatus("disconnected");
      }
    };

    room.on(RoomEvent.TrackSubscribed, attachAudioTrack);
    room.on(RoomEvent.TrackUnsubscribed, detachAudioTrack);
    room.on(RoomEvent.TranscriptionReceived, onTranscription);
    room.on(RoomEvent.Disconnected, onDisconnected);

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
      setStatus("connected");
    } catch (err) {
      isConnectingRef.current = false;
      stopAndCleanupRoom(room, audioContainerRef.current);
      if (roomRef.current === room) {
        roomRef.current = null;
      }
      if (!isUnmountedRef.current) {
        setStatus("error");
        setErrorMessage(
          err instanceof Error ? err.message : "Failed to connect to LiveKit",
        );
      }
    }
  }, []);

  const isConnected = status === "connected";
  const isConnecting = status === "connecting";

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-6 bg-slate-50 p-6 text-slate-900">
      <header className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Speak2Eat</h1>
          <p className="text-sm text-slate-600">
            M0 voice smoke test — LiveKit + Kokoro
          </p>
        </div>
        <span className="rounded-full bg-slate-200 px-3 py-1 text-xs font-medium capitalize text-slate-800">
          {status}
        </span>
      </header>

      <div className="flex items-center gap-3">
        {!isConnected ? (
          <button
            type="button"
            onClick={() => void handleConnect()}
            disabled={isConnecting}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {isConnecting ? "Connecting..." : "Start voice session"}
          </button>
        ) : (
          <button
            type="button"
            onClick={handleDisconnect}
            className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-500"
          >
            Disconnect
          </button>
        )}
      </div>

      {errorMessage && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {errorMessage}
        </div>
      )}

      <section className="flex flex-1 flex-col rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <h2 className="mb-3 text-sm font-semibold text-slate-700">
          Live transcript
        </h2>
        {transcript.length === 0 ? (
          <p className="text-sm text-slate-400">
            Connect and speak to see the transcript here.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {transcript.map((entry) => (
              <li key={entry.id} className="text-sm">
                <span className="font-semibold text-slate-900">
                  {entry.speaker}:{" "}
                </span>
                <span className={entry.final ? "text-slate-800" : "text-slate-500 italic"}>
                  {entry.text}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <div ref={audioContainerRef} className="hidden" />
    </main>
  );
}

export default App;
