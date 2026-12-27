import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChatComposer } from "./ChatComposer";

describe("ChatComposer focus behavior", () => {
  it("keeps focus in the textarea after send, during reply, and after reply finishes", async () => {
    const onSend = vi.fn().mockResolvedValue(true);
    const { rerender } = render(
      <ChatComposer
        isConnected
        isConnecting={false}
        isSending={false}
        isThinking={false}
        showSuggestions={false}
        onSend={onSend}
      />,
    );

    const textarea = screen.getByLabelText("Message");
    textarea.focus();
    expect(textarea).toHaveFocus();

    fireEvent.change(textarea, { target: { value: "Show menu" } });
    await act(async () => {
      fireEvent.keyDown(textarea, { key: "Enter", shiftKey: false });
      await Promise.resolve();
    });
    expect(onSend).toHaveBeenCalledWith("Show menu");
    expect(textarea).toHaveFocus();

    // During sending & waiting for agent reply, textarea stays enabled and focused
    rerender(
      <ChatComposer
        isConnected
        isConnecting
        isSending
        isThinking={false}
        showSuggestions={false}
        onSend={onSend}
      />,
    );
    expect(textarea).not.toBeDisabled();
    expect(textarea).toHaveFocus();

    rerender(
      <ChatComposer
        isConnected
        isConnecting={false}
        isSending={false}
        isThinking
        showSuggestions={false}
        onSend={onSend}
      />,
    );
    expect(textarea).not.toBeDisabled();
    expect(textarea).toHaveFocus();
    expect(screen.getByRole("button", { name: "Send message" })).toBeDisabled();

    // After reply finishes, focus is still in the textarea
    rerender(
      <ChatComposer
        isConnected
        isConnecting={false}
        isSending={false}
        isThinking={false}
        showSuggestions={false}
        onSend={onSend}
      />,
    );
    expect(textarea).toHaveFocus();
  });

  it("keeps focus in the textarea after a failed send", async () => {
    const onSend = vi.fn().mockResolvedValue(false);
    render(
      <ChatComposer
        isConnected
        isConnecting={false}
        isSending={false}
        isThinking={false}
        showSuggestions={false}
        onSend={onSend}
      />,
    );

    const textarea = screen.getByLabelText("Message");
    textarea.focus();
    fireEvent.change(textarea, { target: { value: "Show menu" } });
    await act(async () => {
      fireEvent.keyDown(textarea, { key: "Enter", shiftKey: false });
      await Promise.resolve();
    });

    expect(onSend).toHaveBeenCalledWith("Show menu");
    expect(textarea).toHaveFocus();
    expect(textarea).toHaveValue("Show menu");
  });

  it("does not steal focus if user moved to another control while replying", () => {
    const onSend = vi.fn().mockResolvedValue(true);
    const { rerender } = render(
      <>
        <button type="button">Other control</button>
        <ChatComposer
          isConnected
          isConnecting={false}
          isSending={false}
          isThinking
          showSuggestions={false}
          onSend={onSend}
        />
      </>,
    );

    const other = screen.getByRole("button", { name: "Other control" });
    other.focus();
    expect(other).toHaveFocus();

    rerender(
      <>
        <button type="button">Other control</button>
        <ChatComposer
          isConnected
          isConnecting={false}
          isSending={false}
          isThinking={false}
          showSuggestions={false}
          onSend={onSend}
        />
      </>,
    );
    expect(other).toHaveFocus();
  });

  it("does not focus the textarea when user clicks a suggestion chip", async () => {
    const onSend = vi.fn().mockResolvedValue(true);
    render(
      <ChatComposer
        isConnected
        isConnecting={false}
        isSending={false}
        isThinking={false}
        showSuggestions
        onSend={onSend}
      />,
    );

    const textarea = screen.getByLabelText("Message");
    const chip = screen.getAllByRole("button")[0];
    chip.focus();
    await act(async () => {
      fireEvent.click(chip);
      await Promise.resolve();
    });

    expect(onSend).toHaveBeenCalledTimes(1);
    expect(textarea).not.toHaveFocus();
  });
});
