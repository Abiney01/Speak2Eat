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

  emitStatus(orderingMode: "disabled" | "simulated" | "live", isAgent = true) {
    const encoded = new TextEncoder().encode(
      JSON.stringify({ ordering_mode: orderingMode, agent_state: "listening" }),
    );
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

describe("PracticeBanner", () => {
  it("shows mode-specific banner for unknown/disabled/simulated and hides when live", () => {
    const room = new FakeRoom();
    render(<PracticeBanner room={room as unknown as Room} />);

    // Unknown -> disabled copy
    expect(
      screen.getByText("Practice mode: orders can't be placed"),
    ).toBeInTheDocument();

    // Non-agent sender is ignored
    act(() => {
      room.emitStatus("live", false);
    });
    expect(
      screen.getByText("Practice mode: orders can't be placed"),
    ).toBeInTheDocument();

    // ordering_mode=simulated from agent -> simulated copy
    act(() => {
      room.emitStatus("simulated", true);
    });
    expect(
      screen.getByText("Practice mode: orders are simulated, nothing is sent to Swiggy"),
    ).toBeInTheDocument();

    // ordering_mode=live from agent -> hidden
    act(() => {
      room.emitStatus("live", true);
    });
    expect(
      screen.queryByText("Practice mode: orders are simulated, nothing is sent to Swiggy"),
    ).not.toBeInTheDocument();

    // ordering_mode=disabled from agent -> disabled copy
    act(() => {
      room.emitStatus("disabled", true);
    });
    expect(
      screen.getByText("Practice mode: orders can't be placed"),
    ).toBeInTheDocument();
  });
});
