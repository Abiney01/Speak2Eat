import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { OrderRecord } from "../api";
import { OrderRow } from "../components/OrderRow";
import { Money } from "../components/ui/Money";
import { formatInr, paiseToRupees } from "./format";

function makeOrderWithDate(placed_at: string): OrderRecord {
  return {
    id: 1,
    provider: "SWIGGY",
    restaurant_id: "r1",
    restaurant_name: "Kitchen 1",
    items: [{ id: 1, item_id: "i1", name: "Idli", quantity: 2, price_paise: 10000 }],
    total_paise: 20000,
    status: "PLACED",
    placed_at,
  };
}

describe("INR money formatting", () => {
  it("formats 0, 1 paise, 100000 paise, and 12345678 paise identically across formatInr and Money", () => {
    const cases: Array<[number, string]> = [
      [0, "₹0"],
      [1, "₹0"],
      [100000, "₹1,000"],
      [12345678, "₹1,23,457"],
    ];

    for (const [paise, expected] of cases) {
      const rupees = paiseToRupees(paise);
      expect(formatInr(rupees)).toBe(expected);
      const { unmount } = render(<Money amount={rupees} />);
      expect(screen.getByText(expected)).toBeInTheDocument();
      unmount();
    }
  });
});

describe("OrderRow relative date formatting", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    // 2026-12-13 12:00 IST (06:30 UTC)
    vi.setSystemTime(new Date("2026-12-13T06:30:00Z"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("formats today, yesterday, older dates in IST, and invalid dates", () => {
    const cases: Array<[string, string]> = [
      ["2026-12-13T04:00:00Z", "Today · Swiggy"],
      ["2026-12-12T18:30:00Z", "Today · Swiggy"],
      ["2026-12-12T18:29:00Z", "Yesterday · Swiggy"],
      ["2026-12-10T08:30:00Z", "10 Dec 2026 · Swiggy"],
      ["2026-11-01T04:30:00Z", "1 Nov 2026 · Swiggy"],
      ["not-a-date", "not-a-date · Swiggy"],
    ];

    for (const [iso, expected] of cases) {
      const { unmount } = render(<OrderRow order={makeOrderWithDate(iso)} />);
      expect(screen.getByText(expected)).toBeInTheDocument();
      unmount();
    }
  });
});
