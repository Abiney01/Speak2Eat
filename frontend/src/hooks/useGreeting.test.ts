import { renderHook, act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getGreeting, useGreeting } from "./useGreeting";

describe("getGreeting", () => {
  it("returns morning before 12, afternoon 12-16, and evening from 17", () => {
    expect(getGreeting(null, new Date(2026, 11, 13, 0, 0)).title).toBe(
      "Good morning!",
    );
    expect(getGreeting(null, new Date(2026, 11, 13, 11, 59)).title).toBe(
      "Good morning!",
    );
    expect(getGreeting(null, new Date(2026, 11, 13, 12, 0)).title).toBe(
      "Good afternoon!",
    );
    expect(getGreeting(null, new Date(2026, 11, 13, 16, 59)).title).toBe(
      "Good afternoon!",
    );
    expect(getGreeting(null, new Date(2026, 11, 13, 17, 0)).title).toBe(
      "Good evening!",
    );
    expect(getGreeting(null, new Date(2026, 11, 13, 23, 59)).title).toBe(
      "Good evening!",
    );
  });

  it("includes first name when present and omits it when blank", () => {
    const morning = new Date(2026, 11, 13, 9, 30);
    expect(getGreeting("Asha Rao", morning)).toEqual({
      title: "Good morning, Asha!",
      subtitle: "Craving something delicious today?",
    });
    expect(getGreeting("   ", morning).title).toBe("Good morning!");
  });
});

describe("useGreeting", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("updates when local time crosses a greeting boundary", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 11, 13, 11, 59, 30));

    const { result } = renderHook(() => useGreeting("Bala Iyer"));
    expect(result.current.title).toBe("Good morning, Bala!");

    act(() => {
      vi.advanceTimersByTime(60_000);
    });
    expect(result.current.title).toBe("Good afternoon, Bala!");
  });
});
