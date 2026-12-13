import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { VoiceSessionContext, type VoiceSessionContextValue } from "../hooks/useVoiceSession";
import { VoicePanel } from "./VoicePanel";

function renderVoicePanel(overrides?: Partial<VoiceSessionContextValue>) {
  const value: VoiceSessionContextValue = {
    state: "disconnected",
    mode: "voice",
    sessionId: null,
    connect: vi.fn().mockResolvedValue(undefined),
    disconnect: vi.fn(),
    switchMode: vi.fn().mockResolvedValue(undefined),
    entries: [],
    error: null,
    room: null,
    isSending: false,
    isThinking: false,
    failedMessageId: null,
    chatError: null,
    sendMessage: vi.fn().mockResolvedValue(true),
    retryMessage: vi.fn().mockResolvedValue(true),
    cancelOrderRedirect: vi.fn(),
    registerOrderRedirectHandler: vi.fn(() => () => {}),
    ...overrides,
  };
  return render(
    <VoiceSessionContext.Provider value={value}>
      <VoicePanel onReviewOrder={vi.fn()} />
    </VoiceSessionContext.Provider>,
  );
}

describe("VoicePanel", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("hides Conversation header when disconnected and starts voice or chat from entry buttons", async () => {
    const user = userEvent.setup();
    const connect = vi.fn().mockResolvedValue(undefined);
    renderVoicePanel({ state: "disconnected", connect });

    expect(screen.queryByText("Conversation")).not.toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: "Show transcript" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Start voice session" }));
    expect(connect).toHaveBeenCalledWith("voice");

    await user.click(screen.getByRole("button", { name: "Continue with chat" }));
    expect(connect).toHaveBeenCalledWith("chat");
  });

  it("shows Conversation header with Show transcript switch in voice mode and persists s2e.transcript", async () => {
    const user = userEvent.setup();
    const disconnect = vi.fn();
    const switchMode = vi.fn().mockResolvedValue(undefined);
    renderVoicePanel({
      state: "listening",
      mode: "voice",
      disconnect,
      switchMode,
      entries: [
        { id: "1", speaker: "You", text: "One masala dosa", final: true },
        { id: "2", speaker: "Speak2Eat", text: "Adding masala dosa.", final: true },
      ],
    });

    expect(screen.getByText("Conversation")).toBeInTheDocument();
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

    await user.click(screen.getByRole("button", { name: "Switch to chat" }));
    expect(switchMode).toHaveBeenCalledWith("chat");

    await user.click(screen.getByRole("button", { name: "End session" }));
    expect(disconnect).toHaveBeenCalledTimes(1);
  });

  it("renders chat mode without plate, always-visible log, suggestion chips, composer, and Retry", async () => {
    const user = userEvent.setup();
    const sendMessage = vi.fn().mockResolvedValue(true);
    const retryMessage = vi.fn().mockResolvedValue(true);
    const switchMode = vi.fn().mockResolvedValue(undefined);
    const disconnect = vi.fn();

    const { rerender } = render(
      <VoiceSessionContext.Provider
        value={{
          state: "listening",
          mode: "chat",
          sessionId: "sess-1",
          connect: vi.fn().mockResolvedValue(undefined),
          disconnect,
          switchMode,
          entries: [],
          error: null,
          room: null,
          isSending: false,
          isThinking: false,
          failedMessageId: null,
          chatError: null,
          sendMessage,
          retryMessage,
          cancelOrderRedirect: vi.fn(),
          registerOrderRedirectHandler: vi.fn(() => () => {}),
        }}
      >
        <VoicePanel onReviewOrder={vi.fn()} />
      </VoiceSessionContext.Provider>,
    );

    expect(screen.queryByRole("switch", { name: "Show transcript" })).not.toBeInTheDocument();
    expect(screen.queryByText("Tap to start")).not.toBeInTheDocument();
    expect(screen.queryByText("Thinking")).not.toBeInTheDocument();
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
    const composer = screen.getByLabelText("Message");
    expect(composer).toHaveFocus();

    expect(screen.getByRole("log")).toBeInTheDocument();
    const switchToVoiceBtn = screen.getByRole("button", { name: "Switch to voice" });
    const endChatBtn = screen.getByRole("button", { name: "End chat" });
    expect(switchToVoiceBtn).toBeInTheDocument();
    expect(endChatBtn).toBeInTheDocument();

    await user.click(switchToVoiceBtn);
    expect(switchMode).toHaveBeenCalledWith("voice");
    await user.click(endChatBtn);
    expect(disconnect).toHaveBeenCalledTimes(1);

    // Tapping a suggestion chip fills and sends
    await user.click(screen.getByRole("button", { name: "Something light" }));
    expect(sendMessage).toHaveBeenCalledWith("Something light");

    // Enter sends, Shift+Enter inserts newline
    await user.type(composer, "Line 1{Shift>}{Enter}{/Shift}Line 2{Enter}");
    expect(sendMessage).toHaveBeenCalledWith("Line 1\nLine 2");

    // Counter appears only within 50 chars of 500
    expect(screen.queryByText(/\/500$/)).not.toBeInTheDocument();
    fireEvent.change(composer, { target: { value: "a".repeat(455) } });
    expect(screen.getByText("455/500")).toBeInTheDocument();

    // Thinking indicator & failed send Retry banner
    rerender(
      <VoiceSessionContext.Provider
        value={{
          state: "thinking",
          mode: "chat",
          sessionId: "sess-1",
          connect: vi.fn().mockResolvedValue(undefined),
          disconnect,
          switchMode,
          entries: [
            { id: "m-1", speaker: "You", text: "One dosa", final: true, status: "failed" },
          ],
          error: null,
          room: null,
          isSending: false,
          isThinking: true,
          failedMessageId: "m-1",
          chatError: "Message could not be sent. Try again.",
          sendMessage,
          retryMessage,
          cancelOrderRedirect: vi.fn(),
          registerOrderRedirectHandler: vi.fn(() => () => {}),
        }}
      >
        <VoicePanel onReviewOrder={vi.fn()} />
      </VoiceSessionContext.Provider>,
    );

    const typingLabels = screen.getAllByText("Speak2Eat is typing");
    expect(typingLabels).toHaveLength(1);
    expect(screen.queryByText("Speak2Eat is replying...")).not.toBeInTheDocument();
    const typingItem = typingLabels[0].closest("li");
    const dotsWrapper = typingItem?.querySelector("[aria-hidden='true']");
    expect(dotsWrapper).not.toBeNull();
    const dots = dotsWrapper?.querySelectorAll("span");
    expect(dots).toHaveLength(3);
    expect(dots?.[0].className).toContain("motion-reduce:animate-none");
    expect(dots?.[0].className).toContain("opacity-100");
    expect(dots?.[1].className).toContain("opacity-60");
    expect(dots?.[2].className).toContain("opacity-35");

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(retryMessage).toHaveBeenCalledWith("m-1");

    // Indicator hides once a streaming reply chunk arrives
    rerender(
      <VoiceSessionContext.Provider
        value={{
          state: "thinking",
          mode: "chat",
          sessionId: "sess-1",
          connect: vi.fn().mockResolvedValue(undefined),
          disconnect,
          switchMode,
          entries: [
            { id: "m-1", speaker: "You", text: "One dosa", final: true, status: "sent" },
            { id: "r-1", speaker: "Speak2Eat", text: "Adding", final: false },
          ],
          error: null,
          room: null,
          isSending: false,
          isThinking: true,
          failedMessageId: null,
          chatError: null,
          sendMessage,
          retryMessage,
          cancelOrderRedirect: vi.fn(),
          registerOrderRedirectHandler: vi.fn(() => () => {}),
        }}
      >
        <VoicePanel onReviewOrder={vi.fn()} />
      </VoiceSessionContext.Provider>,
    );
    expect(screen.queryByText("Speak2Eat is typing")).not.toBeInTheDocument();
  });

  it("renders in-chat Review order button with md:hidden and navigates only on click", async () => {
    const user = userEvent.setup();
    const onReviewOrder = vi.fn();

    render(
      <VoiceSessionContext.Provider
        value={{
          state: "listening",
          mode: "chat",
          sessionId: "sess-1",
          connect: vi.fn().mockResolvedValue(undefined),
          disconnect: vi.fn(),
          switchMode: vi.fn().mockResolvedValue(undefined),
          entries: [
            {
              id: "r-chk",
              speaker: "Speak2Eat",
              text: "Your order summary is ready.",
              final: true,
              source: "chat",
              checkoutReady: true,
            },
          ],
          error: null,
          room: null,
          isSending: false,
          isThinking: false,
          failedMessageId: null,
          chatError: null,
          sendMessage: vi.fn().mockResolvedValue(true),
          retryMessage: vi.fn().mockResolvedValue(true),
          cancelOrderRedirect: vi.fn(),
          registerOrderRedirectHandler: vi.fn(() => () => {}),
        }}
      >
        <VoicePanel onReviewOrder={onReviewOrder} />
      </VoiceSessionContext.Provider>,
    );

    const reviewBtn = screen.getByRole("button", { name: "Review order" });
    expect(reviewBtn).toHaveClass("md:hidden");
    expect(onReviewOrder).not.toHaveBeenCalled();

    await user.click(reviewBtn);
    expect(onReviewOrder).toHaveBeenCalledTimes(1);
  });
});
