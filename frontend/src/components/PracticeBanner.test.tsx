import { act, render, screen } from "@testing-library/react";
import { ParticipantKind, RoomEvent, type Room } from "livekit-client";
import { describe, expect, it } from "vitest";
import { TOPIC_STATUS } from "../hooks/useAgentStatus";
import { PracticeBanner } from "./PracticeBanner";

type DataListener = (...args: unknown[]) => void;

class FakeRoom {
  localParticipant = { identity: "user-1" };
  private listeners = new Set<DataListener>();

  on(event: RoomEvent, cb: DataListener) {
    if (event === RoomEvent.DataReceived) {
      this.listeners.add(cb);
    }
  }

  off(event: RoomEvent, cb: DataListener) {
    if (event === RoomEvent.DataReceived) {
      this.listeners.delete(cb);
    }
  }

  emitRawStatus(payloadObj: Record<string, unknown>, isAgent = true) {
    const encoded = new TextEncoder().encode(JSON.stringify(payloadObj));
    const participant = {
      identity: isAgent ? "speak2eat-agent" : "user-1",
      isAgent,
      kind: isAgent ? ParticipantKind.AGENT : ParticipantKind.STANDARD,
    };
    for (const cb of this.listeners) {
      cb(encoded, participant, undefined, TOPIC_STATUS);
    }
  }
}

const BANNER_TITLE = "Practice mode";
const BANNER_TEXT =
  "You're ordering in a simulated environment. No real order will be placed.";

describe("PracticeBanner", () => {
  it("shows neutral sentence-case banner only when ordering_mode is simulated", () => {
    const room = new FakeRoom();
    render(<PracticeBanner room={room as unknown as Room} />);

    // Missing / initial status -> hidden
    expect(screen.queryByText(BANNER_TEXT)).not.toBeInTheDocument();

    // Non-agent sender is ignored
    act(() => {
      room.emitRawStatus({ ordering_mode: "simulated", agent_state: "listening" }, false);
    });
    expect(screen.queryByText(BANNER_TEXT)).not.toBeInTheDocument();

    // ordering_mode=simulated from agent -> shown with neutral tokens (role=status)
    act(() => {
      room.emitRawStatus({ ordering_mode: "simulated", agent_state: "listening" }, true);
    });
    const banner = screen.getByRole("status");
    expect(banner).toHaveTextContent(BANNER_TITLE);
    expect(banner).toHaveTextContent(BANNER_TEXT);
    expect(banner.className).toContain("bg-tint");
    expect(banner.className).not.toContain("bg-alert");
    expect(banner.className).not.toContain("bg-live");

    // ordering_mode=disabled, live, missing, or garbage -> hidden
    for (const badPayload of [
      { ordering_mode: "disabled", agent_state: "listening" },
      { ordering_mode: "live", agent_state: "listening" },
      { agent_state: "listening" },
      { ordering_mode: "garbage", agent_state: "listening" },
    ]) {
      act(() => {
        room.emitRawStatus(badPayload, true);
      });
      expect(screen.queryByText(BANNER_TEXT)).not.toBeInTheDocument();
    }
  });
});
