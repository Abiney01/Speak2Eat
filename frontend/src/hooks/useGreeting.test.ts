import { renderHook, act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getGreeting, useGreeting } from "./useGreeting";

describe("getGreeting", () => {
  it("returns morning 05-11, afternoon 12-16, and evening 17-04 in IST", () => {
    // 00:00 IST == 18:30 UTC previous day
    expect(getGreeting(null, new Date("2026-12-12T18:30:00Z")).title).toBe(
      "Good evening!",
    );
    // 05:00 IST == 23:30 UTC previous day
    expect(getGreeting(null, new Date("2026-12-12T23:30:00Z")).title).toBe(
      "Good morning!",
    );
    // 11:59 IST == 06:29 UTC
    expect(getGreeting(null, new Date("2026-12-13T06:29:00Z")).title).toBe(
      "Good morning!",
    );
    // 12:00 IST == 06:30 UTC
    expect(getGreeting(null, new Date("2026-12-13T06:30:00Z")).title).toBe(
      "Good afternoon!",
    );
    // 16:59 IST == 11:29 UTC
    expect(getGreeting(null, new Date("2026-12-13T11:29:00Z")).title).toBe(
      "Good afternoon!",
    );
    // 17:00 IST == 11:30 UTC
    expect(getGreeting(null, new Date("2026-12-13T11:30:00Z")).title).toBe(
      "Good evening!",
    );
    // 23:59 IST == 18:29 UTC
    expect(getGreeting(null, new Date("2026-12-13T18:29:00Z")).title).toBe(
      "Good evening!",
    );
  });

  it("includes first name when present and omits it when blank", () => {
    // 09:30 IST == 04:00 UTC
    const morning = new Date("2026-12-13T04:00:00Z");
    expect(getGreeting("Asha Rao", morning)).toEqual({
      title: "Good morning, Asha!",
      subtitle: "Craving something delicious today?",
      period: "morning",
    });
    expect(getGreeting("   ", morning).title).toBe("Good morning!");
  });
});

describe("useGreeting", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("updates when IST time crosses a greeting boundary", () => {
    vi.useFakeTimers();
    // 11:59:30 IST == 06:29:30 UTC
    vi.setSystemTime(new Date("2026-12-13T06:29:30Z"));

    const { result } = renderHook(() => useGreeting("Bala Iyer"));
    expect(result.current.title).toBe("Good morning, Bala!");
    expect(result.current.period).toBe("morning");

    act(() => {
      vi.advanceTimersByTime(60_000);
    });
    expect(result.current.title).toBe("Good afternoon, Bala!");
    expect(result.current.period).toBe("afternoon");
  });
});
