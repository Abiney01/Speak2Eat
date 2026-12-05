import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { VoiceSessionContext, type VoiceSessionContextValue } from "../hooks/useVoiceSession";
import { VoicePanel } from "./VoicePanel";

function renderVoicePanel(overrides?: Partial<VoiceSessionContextValue>) {
  const value: VoiceSessionContextValue = {
    state: "disconnected",
    connect: vi.fn().mockResolvedValue(undefined),
    disconnect: vi.fn(),
    entries: [],
    error: null,
    room: null,
    ...overrides,
  };
  return render(
    <VoiceSessionContext.Provider value={value}>
      <VoicePanel />
    </VoiceSessionContext.Provider>,
  );
}

describe("VoicePanel", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("defaults Show transcript to off, persists toggle in s2e.transcript, and shows collected entries", async () => {
    const user = userEvent.setup();
    renderVoicePanel({
      entries: [
        { id: "1", speaker: "You", text: "One masala dosa", final: true },
        { id: "2", speaker: "Speak2Eat", text: "Adding masala dosa.", final: true },
      ],
    });

    const toggle = screen.getByRole("switch", { name: "Show transcript" });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    expect(screen.queryByRole("log")).not.toBeInTheDocument();

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-checked", "true");
    expect(window.localStorage.getItem("s2e.transcript")).toBe("true");

    const log = screen.getByRole("log");
    expect(log).toHaveAttribute("aria-live", "polite");
    expect(log).toHaveTextContent("One masala dosa");
    expect(log).toHaveTextContent("Adding masala dosa.");
  });

  it("calls connect on Start voice session and disconnect on End session", async () => {
    const user = userEvent.setup();
    const connect = vi.fn().mockResolvedValue(undefined);
    const disconnect = vi.fn();

    const { rerender } = renderVoicePanel({ state: "disconnected", connect, disconnect });
    await user.click(screen.getByRole("button", { name: "Start voice session" }));
    expect(connect).toHaveBeenCalledTimes(1);

    rerender(
      <VoiceSessionContext.Provider
        value={{
          state: "thinking",
          connect,
          disconnect,
          entries: [],
          error: null,
          room: null,
        }}
      >
        <VoicePanel />
      </VoiceSessionContext.Provider>,
    );
    expect(screen.getByText("Thinking")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "End session" }));
    expect(disconnect).toHaveBeenCalledTimes(1);
  });
});
