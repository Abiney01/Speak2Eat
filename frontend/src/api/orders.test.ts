import { describe, expect, it, vi } from "vitest";
import { parseOrderListResponse } from "./orders";

describe("parseOrderListResponse", () => {
  it("parses valid response, drops malformed rows and bad-item orders, and logs count only", () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const parsed = parseOrderListResponse({
      items: [
        {
          id: 1,
          provider: "SWIGGY",
          status: "SIMULATED",
          total_paise: 28500,
          restaurant_id: "r1",
          restaurant_name: "Dakshin Spice",
          placed_at: "2026-12-06T12:00:00Z",
          items: [
            { id: 10, item_id: "i1", name: "Masala dosa", quantity: 2, price_paise: 14250 },
          ],
        },
        {
          id: 2,
          provider: "ZOMATO",
          status: "MYSTERY_STATUS",
          total_paise: 10000,
          restaurant_id: "r2",
          restaurant_name: "Chai Point",
          placed_at: "2026-12-06T11:00:00Z",
          items: [],
        },
        // Valid header + bad item (quantity 0) -> drops whole order
        {
          id: 5,
          provider: "SWIGGY",
          status: "PLACED",
          total_paise: 10000,
          restaurant_id: "r5",
          restaurant_name: "SecretBadItemRest",
          placed_at: "2026-12-06T09:00:00Z",
          items: [
            { id: 50, item_id: "i5", name: "SecretBadDish", quantity: 0, price_paise: 10000 },
          ],
        },
        // Missing fields -> dropped without crashing
        { id: 3, provider: "SWIGGY" },
        // Garbage types -> dropped
        "not-an-object",
        // Huge number (> MAX_SAFE_PAISE) -> dropped
        {
          id: 4,
          provider: "SWIGGY",
          status: "PLACED",
          total_paise: 9_999_999_999,
          restaurant_id: "r3",
          restaurant_name: "Huge",
          placed_at: "2026-12-06T10:00:00Z",
          items: [],
        },
      ],
      next_cursor: "cur-1",
      has_more: true,
    });

    expect(parsed.items).toHaveLength(2);
    expect(parsed.items[0].total_paise).toBe(28500);
    expect(parsed.items[1].status).toBe("MYSTERY_STATUS");
    expect(parsed.next_cursor).toBe("cur-1");
    expect(parsed.has_more).toBe(true);
    expect(warnSpy).toHaveBeenCalledWith("Dropped 4 invalid order row(s).");
    expect(warnSpy.mock.calls[0][0]).not.toContain("SecretBad");
    warnSpy.mockRestore();
  });

  it("throws on non-object or missing items array", () => {
    expect(() => parseOrderListResponse(null)).toThrow();
    expect(() => parseOrderListResponse({ items: "bad" })).toThrow();
  });
});
