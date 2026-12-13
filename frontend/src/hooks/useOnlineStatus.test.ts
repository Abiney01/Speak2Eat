import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useOnlineStatus } from "./useOnlineStatus";

describe("useOnlineStatus", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: true,
    });
  });

  it("transitions between online, offline, and reconnecting via events and /health", async () => {
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: true,
    });
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue({ ok: true } as Response);

    const { result } = renderHook(() => useOnlineStatus());
    await waitFor(() => expect(result.current).toBe("online"));
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    act(() => {
      Object.defineProperty(navigator, "onLine", {
        configurable: true,
        value: false,
      });
      window.dispatchEvent(new Event("offline"));
    });
    expect(result.current).toBe("offline");

    let resolveHealth!: (res: Response) => void;
    fetchSpy.mockReturnValueOnce(
      new Promise<Response>((resolve) => {
        resolveHealth = resolve;
      }),
    );

    act(() => {
      Object.defineProperty(navigator, "onLine", {
        configurable: true,
        value: true,
      });
      window.dispatchEvent(new Event("online"));
    });
    expect(result.current).toBe("reconnecting");

    await act(async () => {
      resolveHealth({ ok: true } as Response);
    });
    expect(result.current).toBe("online");
  });

  it("stays reconnecting when /health probe fails while navigator.onLine is true", async () => {
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: true,
    });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network error"));

    const { result } = renderHook(() => useOnlineStatus());
    await waitFor(() => expect(result.current).toBe("reconnecting"));
  });
});
