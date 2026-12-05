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

  emitStatus(orderingEnabled: boolean, isAgent = true) {
    const encoded = new TextEncoder().encode(
      JSON.stringify({ ordering_enabled: orderingEnabled, agent_state: "listening" }),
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
  it("shows banner when status is unknown, hides when ordering_enabled=true, and shows when false", () => {
    const room = new FakeRoom();
    render(<PracticeBanner room={room as unknown as Room} />);

    // Unknown -> shown
    expect(
      screen.getByText("Practice mode. Orders are not sent to Swiggy."),
    ).toBeInTheDocument();

    // Non-agent sender is ignored
    act(() => {
      room.emitStatus(true, false);
    });
    expect(
      screen.getByText("Practice mode. Orders are not sent to Swiggy."),
    ).toBeInTheDocument();

    // ordering_enabled=true from agent -> hidden
    act(() => {
      room.emitStatus(true, true);
    });
    expect(
      screen.queryByText("Practice mode. Orders are not sent to Swiggy."),
    ).not.toBeInTheDocument();

    // ordering_enabled=false from agent -> shown
    act(() => {
      room.emitStatus(false, true);
    });
    expect(
      screen.getByText("Practice mode. Orders are not sent to Swiggy."),
    ).toBeInTheDocument();
  });
});
