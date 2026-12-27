import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HeaderInsightCardData } from "../api";
import * as onlineStatusHook from "../hooks/useOnlineStatus";
import { HeaderInsightCard } from "./HeaderInsightCard";
import { TopBar } from "./TopBar";

const THREE_CARDS: HeaderInsightCardData[] = [
  {
    kind: "fact",
    badge: "Fun Fact",
    line1: "You ordered Masala dosa 2 times",
    line2: "this month — clearly a favorite!",
    highlight: "Masala dosa 2 times",
  },
  {
    kind: "fact",
    badge: "Fun Fact",
    line1: "Your latest pick was",
    line2: "Dakshin Tiffin House!",
    highlight: "Dakshin Tiffin House",
  },
  {
    kind: "recommendation",
    badge: "Craving now",
    line1: "How about Idli with chutney",
    line2: "for your morning craving?",
    highlight: "Idli with chutney",
  },
];

function mockReducedMotion(matches: boolean) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query === "(prefers-reduced-motion: reduce)" ? matches : false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

describe("HeaderInsightCard", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    mockReducedMotion(false);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows loading skeleton while fetching and calm fallback on error", () => {
    const { rerender } = render(<HeaderInsightCard isLoading />);
    expect(screen.getByLabelText("Loading insight")).toBeInTheDocument();

    rerender(<HeaderInsightCard isError />);
    expect(screen.getByText("Insights unavailable right now.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pause insights/i })).not.toBeInTheDocument();
  });

  it("renders plain text with bold accent highlight and does not parse HTML", () => {
    render(
      <HeaderInsightCard
        cards={[
          {
            kind: "fact",
            badge: "Fun Fact",
            line1: "You ordered <b>biryani</b>",
            line2: "twice this week!",
            highlight: "<b>biryani</b>",
          },
        ]}
      />,
    );
    const highlighted = screen.getByText("<b>biryani</b>");
    expect(highlighted.tagName).toBe("STRONG");
    expect(highlighted).toHaveClass("text-accent");
    // Single card -> no rotation or controls
    expect(screen.queryByRole("button", { name: /Pause insights/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Next insight/i })).not.toBeInTheDocument();
  });

  it("rotates every 5 seconds, updates badge, and has no aria-live on card text", () => {
    const { container, unmount } = render(<HeaderInsightCard cards={THREE_CARDS} />);
    expect(container.querySelector("[aria-live]")).not.toBeInTheDocument();
    expect(screen.getByText("Fun Fact")).toBeInTheDocument();
    expect(screen.getByText(/Masala dosa 2 times/)).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.getByText("Dakshin Tiffin House")).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.getByText("Craving now")).toBeInTheDocument();
    expect(screen.getByText("Idli with chutney")).toBeInTheDocument();

    const clearSpy = vi.spyOn(window, "clearInterval");
    unmount();
    expect(clearSpy).toHaveBeenCalled();
  });

  it("pauses on hover and focus and resumes when leaving", () => {
    const { container } = render(<HeaderInsightCard cards={THREE_CARDS} />);
    const card = container.firstElementChild as HTMLElement;

    // Hover pauses
    fireEvent.mouseEnter(card);
    act(() => vi.advanceTimersByTime(10000));
    expect(screen.getByText(/Masala dosa 2 times/)).toBeInTheDocument();
    fireEvent.mouseLeave(card);

    // Focus pauses
    fireEvent.focus(card);
    act(() => vi.advanceTimersByTime(10000));
    expect(screen.getByText(/Masala dosa 2 times/)).toBeInTheDocument();
    fireEvent.blur(card);

    // No play/pause button rendered
    expect(screen.queryByRole("button", { name: /Pause insights|Play insights/i })).not.toBeInTheDocument();

    // Resumes after hover & focus end
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByText("Dakshin Tiffin House")).toBeInTheDocument();
  });

  it("resets to the first card cleanly when cards change", () => {
    const { rerender } = render(<HeaderInsightCard cards={THREE_CARDS} />);
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByText("Dakshin Tiffin House")).toBeInTheDocument();

    rerender(
      <HeaderInsightCard
        cards={[
          {
            kind: "recommendation",
            badge: "Craving now",
            line1: "Try Dal khichdi",
            line2: "tonight!",
            highlight: "Dal khichdi",
          },
          THREE_CARDS[0],
        ]}
      />,
    );
    expect(screen.getByText("Dal khichdi")).toBeInTheDocument();
  });

  it("disables auto-rotation and shows 44px previous/next buttons under reduced motion", () => {
    mockReducedMotion(true);
    render(<HeaderInsightCard cards={THREE_CARDS} />);

    expect(screen.queryByRole("button", { name: /Pause insights/i })).not.toBeInTheDocument();
    const prevBtn = screen.getByRole("button", { name: "Previous insight" });
    const nextBtn = screen.getByRole("button", { name: "Next insight" });
    expect(prevBtn).toHaveClass("min-h-11", "min-w-11");
    expect(nextBtn).toHaveClass("min-h-11", "min-w-11");

    act(() => vi.advanceTimersByTime(15000));
    expect(screen.getByText(/Masala dosa 2 times/)).toBeInTheDocument();

    fireEvent.click(nextBtn);
    expect(screen.getByText("Dakshin Tiffin House")).toBeInTheDocument();

    fireEvent.click(prevBtn);
    expect(screen.getByText(/Masala dosa 2 times/)).toBeInTheDocument();
  });
});

describe("TopBar status indicator", () => {
  it("renders distinct dot styles and sr-only labels with no visible Online text", () => {
    const spy = vi.spyOn(onlineStatusHook, "useOnlineStatus");

    spy.mockReturnValue("online");
    const { rerender } = render(<TopBar userName="Asha" />);
    expect(screen.getByText("Connection status: Online")).toHaveClass("sr-only");
    expect(document.querySelector(".bg-online.rounded-pill")).toBeInTheDocument();

    spy.mockReturnValue("reconnecting");
    rerender(<TopBar userName="Asha" />);
    expect(screen.getByText("Connection status: Reconnecting")).toHaveClass("sr-only");
    expect(document.querySelector(".border-line-strong.bg-surface")).toBeInTheDocument();

    spy.mockReturnValue("offline");
    rerender(<TopBar userName="Asha" />);
    expect(screen.getByText("Connection status: Offline")).toHaveClass("sr-only");
    expect(document.querySelector(".bg-ink")).toBeInTheDocument();
  });
});
