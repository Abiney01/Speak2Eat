import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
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
} from "./api";
import {
  PlateIndicator,
  type VoiceState,
} from "./components/PlateIndicator";
import {
  TranscriptList,
  type TranscriptEntry,
} from "./components/TranscriptList";
import { UserMenu } from "./components/UserMenu";
import { Skeleton } from "./components/ui";
import {
  CURRENT_USER_QUERY_KEY,
  useCurrentUser,
  useDeleteAccount,
  useLogout,
} from "./hooks/useAuth";
import { useOperator } from "./hooks/useOperators";
import { useProfile } from "./hooks/useProfile";
import { OperatorPage } from "./pages/OperatorPage";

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
  const queryClient = useQueryClient();
  const { data: user } = useCurrentUser();
  const { data: profile } = useProfile();
  const { selectedOperator, isLoading: isOperatorLoading } = useOperator();
  const logoutMutation = useLogout();
  const deleteAccountMutation = useDeleteAccount();

  const [showOperatorPicker, setShowOperatorPicker] = useState(false);
  const [showDeleteForm, setShowDeleteForm] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const [voiceState, setVoiceState] = useState<VoiceState>("disconnected");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);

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
    if (roomNameRef.current) {
      void releaseLiveKitSession(roomNameRef.current);
      roomNameRef.current = null;
    }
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
      if (roomNameRef.current) {
        void releaseLiveKitSession(roomNameRef.current);
        roomNameRef.current = null;
      }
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
      const { token, url, room: allocatedRoom } = await fetchLiveKitToken();
      roomNameRef.current = allocatedRoom;
      if (isUnmountedRef.current) {
        void releaseLiveKitSession(allocatedRoom);
        roomNameRef.current = null;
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
        if (err instanceof ApiError && err.status === 401) {
          setVoiceState("disconnected");
          void queryClient.invalidateQueries({ queryKey: CURRENT_USER_QUERY_KEY });
          return;
        }
        setVoiceState("error");
        setErrorMessage(
          err instanceof Error ? err.message : "Failed to connect to LiveKit",
        );
      }
    }
  }, [queryClient, upsertTranscript]);

  const handleLogout = useCallback(async () => {
    handleDisconnect();
    await logoutMutation.mutateAsync();
    if (!isUnmountedRef.current) {
      setTranscript([]);
      setErrorMessage(null);
      setShowDeleteForm(false);
    }
  }, [handleDisconnect, logoutMutation]);

  const handleDeleteAccount = useCallback(
    async (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      if (deleteAccountMutation.isPending) return;
      setDeleteError(null);
      try {
        await deleteAccountMutation.mutateAsync(deletePassword);
        handleDisconnect();
        if (!isUnmountedRef.current) {
          setTranscript([]);
          setErrorMessage(null);
          setDeletePassword("");
          setShowDeleteForm(false);
        }
      } catch (err) {
        if (!isUnmountedRef.current) {
          setDeleteError(
            err instanceof Error ? err.message : "Unable to delete account data.",
          );
        }
      }
    },
    [deleteAccountMutation, deletePassword, handleDisconnect],
  );

  const isActive = voiceState === "listening" || voiceState === "speaking";
  const isConnecting = voiceState === "connecting";

  if (isOperatorLoading) {
    return (
      <main className="min-h-screen bg-bg text-ink flex items-center justify-center px-4">
        <div className="w-full max-w-md space-y-3">
          <Skeleton label="Loading food apps" className="h-8 w-44" />
          <Skeleton className="h-44 w-full rounded-panel" />
        </div>
      </main>
    );
  }

  if (!selectedOperator || showOperatorPicker) {
    return (
      <OperatorPage
        onContinue={() => setShowOperatorPicker(false)}
        onBack={selectedOperator ? () => setShowOperatorPicker(false) : undefined}
      />
    );
  }

  return (
    <div className="min-h-screen bg-bg text-ink">
      <div className="bg-alert-soft px-4 py-2 text-center text-sm text-alert">
        Practice mode. Orders are not sent to Swiggy.
      </div>

      <main className="mx-auto flex max-w-[1120px] flex-col gap-8 px-4 py-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-8">
        <header className="flex items-baseline justify-between gap-4">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Speak2Eat
          </h1>
          <div className="flex items-center gap-3 text-sm text-ink-soft">
            {user ? (
              <UserMenu
                displayName={profile?.name ?? user.email}
                operatorLabel={selectedOperator.label}
                onSwitchOperator={() => setShowOperatorPicker(true)}
                onLogout={() => void handleLogout()}
                onToggleDeleteForm={() => {
                  setShowDeleteForm((v) => !v);
                  setDeleteError(null);
                }}
              />
            ) : (
              <span>Voice preview</span>
            )}
          </div>
        </header>

        <>
          {showDeleteForm && (
            <section
              aria-label="Delete account data"
              className="mx-auto w-full max-w-md rounded-2xl border border-line bg-surface p-4"
            >
              <p className="mb-3 text-sm text-ink-soft">
                Enter your password to permanently delete your account,
                preferences, order history, and tokens.
              </p>
              <form
                onSubmit={(e) => void handleDeleteAccount(e)}
                className="flex flex-col gap-3 sm:flex-row sm:items-center"
              >
                <input
                  type="password"
                  required
                  placeholder="Current password"
                  value={deletePassword}
                  onChange={(e) => setDeletePassword(e.target.value)}
                  className="flex-1 rounded-lg border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-ink focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={deleteAccountMutation.isPending}
                  className="rounded-lg bg-alert-soft px-4 py-2 text-sm font-medium text-alert disabled:opacity-50"
                >
                  {deleteAccountMutation.isPending ? "Deleting..." : "Confirm delete"}
                </button>
              </form>
              {deleteError && (
                <p role="alert" className="mt-2 text-sm text-alert">
                  {deleteError}
                </p>
              )}
            </section>
          )}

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
                Privacy notice: hosted speech-to-text sends your voice to
                OpenAI during a session. Speak2Eat stores your account email,
                preferences, and orders until you delete them (transcripts are
                not stored by default). Use &ldquo;Delete data&rdquo; above to
                erase all stored data at any time.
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
        </>

        <div ref={audioContainerRef} className="hidden" />
      </main>
    </div>
  );
}

export default App;
