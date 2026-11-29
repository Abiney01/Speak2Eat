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
  deleteMyData,
  fetchCurrentUser,
  fetchLiveKitToken,
  loginUser,
  logoutUser,
  registerUser,
  releaseLiveKitSession,
  type AuthUser,
} from "./api";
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
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authSubmitting, setAuthSubmitting] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [showDeleteForm, setShowDeleteForm] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteSubmitting, setDeleteSubmitting] = useState(false);

  const [voiceState, setVoiceState] = useState<VoiceState>("disconnected");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);

  const isUnmountedRef = useRef(false);
  const isConnectingRef = useRef(false);
  const authCheckedRef = useRef(false);
  const roomRef = useRef<Room | null>(null);
  const roomNameRef = useRef<string | null>(null);
  const audioContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    isUnmountedRef.current = false;
    const audioContainer = audioContainerRef.current;

    if (!authCheckedRef.current) {
      authCheckedRef.current = true;
      void fetchCurrentUser()
        .then((currentUser) => {
          if (!isUnmountedRef.current) {
            setUser(currentUser);
            setAuthLoading(false);
          }
        })
        .catch(() => {
          if (!isUnmountedRef.current) {
            setUser(null);
            setAuthLoading(false);
          }
        });
    }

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
          setUser(null);
          setVoiceState("disconnected");
          setAuthError("Please sign in to start a voice session.");
          return;
        }
        setVoiceState("error");
        setErrorMessage(
          err instanceof Error ? err.message : "Failed to connect to LiveKit",
        );
      }
    }
  }, [upsertTranscript]);

  const handleAuthSubmit = useCallback(
    async (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      if (authSubmitting) return;
      setAuthSubmitting(true);
      setAuthError(null);
      try {
        const authenticated =
          authMode === "register"
            ? await registerUser(email, password)
            : await loginUser(email, password);
        if (!isUnmountedRef.current) {
          setUser(authenticated);
          setPassword("");
        }
      } catch (err) {
        if (!isUnmountedRef.current) {
          setAuthError(
            err instanceof Error ? err.message : "Authentication failed",
          );
        }
      } finally {
        if (!isUnmountedRef.current) {
          setAuthSubmitting(false);
        }
      }
    },
    [authMode, authSubmitting, email, password],
  );

  const handleLogout = useCallback(async () => {
    handleDisconnect();
    await logoutUser();
    if (!isUnmountedRef.current) {
      setUser(null);
      setTranscript([]);
      setErrorMessage(null);
      setShowDeleteForm(false);
    }
  }, [handleDisconnect]);

  const handleDeleteAccount = useCallback(
    async (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      if (deleteSubmitting) return;
      setDeleteSubmitting(true);
      setDeleteError(null);
      try {
        await deleteMyData(deletePassword);
        handleDisconnect();
        if (!isUnmountedRef.current) {
          setUser(null);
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
      } finally {
        if (!isUnmountedRef.current) {
          setDeleteSubmitting(false);
        }
      }
    },
    [deletePassword, deleteSubmitting, handleDisconnect],
  );

  const isActive = voiceState === "listening" || voiceState === "speaking";
  const isConnecting = voiceState === "connecting";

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
              <>
                <span>{user.email}</span>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="rounded-lg border border-line bg-surface px-3 py-1 text-ink transition-colors hover:border-ink"
                >
                  Sign out
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShowDeleteForm((v) => !v);
                    setDeleteError(null);
                  }}
                  className="rounded-lg border border-line bg-surface px-3 py-1 text-alert transition-colors hover:border-alert"
                >
                  Delete data
                </button>
              </>
            ) : (
              <span>Voice preview</span>
            )}
          </div>
        </header>

        {authLoading ? (
          <p className="py-8 text-center text-sm text-ink-soft">Checking session...</p>
        ) : !user ? (
          <section
            aria-label="Account sign in"
            className="mx-auto w-full max-w-sm rounded-2xl border border-line bg-surface p-6"
          >
            <h2 className="mb-4 text-lg font-semibold">
              {authMode === "login" ? "Sign in" : "Create account"}
            </h2>
            <form onSubmit={(e) => void handleAuthSubmit(e)} className="flex flex-col gap-4">
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-ink-soft">Email</span>
                <input
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="rounded-lg border border-line bg-bg px-3 py-2 text-base text-ink focus:border-ink focus:outline-none"
                />
              </label>

              <label className="flex flex-col gap-1 text-sm">
                <span className="text-ink-soft">
                  Password{authMode === "register" ? " (10+ characters)" : ""}
                </span>
                <input
                  type="password"
                  required
                  minLength={authMode === "register" ? 10 : 1}
                  maxLength={128}
                  autoComplete={
                    authMode === "register" ? "new-password" : "current-password"
                  }
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="rounded-lg border border-line bg-bg px-3 py-2 text-base text-ink focus:border-ink focus:outline-none"
                />
              </label>

              {authError && (
                <p role="alert" className="rounded-lg bg-alert-soft px-3 py-2 text-sm text-alert">
                  {authError}
                </p>
              )}

              <button
                type="submit"
                disabled={authSubmitting}
                className="min-h-11 rounded-full bg-go px-6 text-base font-medium text-go-ink transition-opacity hover:opacity-90 disabled:opacity-50"
              >
                {authSubmitting
                  ? "Please wait..."
                  : authMode === "login"
                    ? "Sign in"
                    : "Create account"}
              </button>
            </form>

            <button
              type="button"
              onClick={() => {
                setAuthMode((m) => (m === "login" ? "register" : "login"));
                setAuthError(null);
              }}
              className="mt-4 text-sm text-ink-soft underline hover:text-ink"
            >
              {authMode === "login"
                ? "Need an account? Create one"
                : "Already have an account? Sign in"}
            </button>
          </section>
        ) : (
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
                    disabled={deleteSubmitting}
                    className="rounded-lg bg-alert-soft px-4 py-2 text-sm font-medium text-alert disabled:opacity-50"
                  >
                    {deleteSubmitting ? "Deleting..." : "Confirm delete"}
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
        )}

        <div ref={audioContainerRef} className="hidden" />
      </main>
    </div>
  );
}

export default App;
