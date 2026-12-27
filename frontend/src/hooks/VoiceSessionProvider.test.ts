import { Track } from "livekit-client";
import { describe, expect, it, vi } from "vitest";
import { disableAndUnpublishMic } from "./VoiceSessionProvider";

describe("disableAndUnpublishMic", () => {
  it("does not throw when unpublishTrack clears pub.track to undefined", async () => {
    const stop = vi.fn();
    const track = { stop };
    const pub: { source: Track.Source; track?: { stop: () => void } } = {
      source: Track.Source.Microphone,
      track,
    };

    const room = {
      localParticipant: {
        setMicrophoneEnabled: vi.fn().mockResolvedValue(undefined),
        unpublishTrack: vi.fn().mockImplementation(async () => {
          // Simulate livekit-client clearing pub.track during unpublish
          pub.track = undefined;
        }),
        trackPublications: new Map([["mic-1", pub]]),
      },
    };

    await expect(disableAndUnpublishMic(room as never)).resolves.toBeUndefined();
    expect(room.localParticipant.setMicrophoneEnabled).toHaveBeenCalledWith(false);
    expect(room.localParticipant.unpublishTrack).toHaveBeenCalledWith(track, true);
    expect(stop).toHaveBeenCalledTimes(1);
  });

  it("skips publications whose track is already undefined", async () => {
    const room = {
      localParticipant: {
        setMicrophoneEnabled: vi.fn().mockResolvedValue(undefined),
        unpublishTrack: vi.fn(),
        trackPublications: new Map([
          ["mic-1", { source: Track.Source.Microphone, track: undefined }],
        ]),
      },
    };

    await expect(disableAndUnpublishMic(room as never)).resolves.toBeUndefined();
    expect(room.localParticipant.unpublishTrack).not.toHaveBeenCalled();
  });
});
