import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { ProfilePage } from "./ProfilePage";

function renderProfilePage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ProfilePage onBackToVoice={() => {}} />
    </QueryClientProvider>,
  );
}

describe("ProfilePage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders loading skeleton and error retry state", async () => {
    vi.spyOn(api, "fetchPreferences").mockRejectedValueOnce(
      new Error("Backend unreachable"),
    );
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    renderProfilePage();
    expect(screen.getByLabelText("Loading taste profile")).toBeInTheDocument();
    expect(await screen.findByText("Backend unreachable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("renders editors, saves preferences, removes favorites, and wipes taste data", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: ["peanuts"],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: ["okra"],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([
      {
        id: 11,
        provider: "SWIGGY",
        restaurant_id: "r1",
        name: "Dakshin Spice",
        created_at: "2026-12-06T12:00:00Z",
      },
    ]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([
      {
        id: 22,
        provider: "SWIGGY",
        restaurant_id: "r1",
        item_id: "i1",
        name: "Masala Dosa",
        price_paise: 14000,
        last_ordered_at: "2026-12-06T12:00:00Z",
        order_count: 3,
        created_at: "2026-12-06T12:00:00Z",
      },
    ]);

    const updateSpy = vi.spyOn(api, "updatePreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "spicy",
      diet: "veg",
      allergies: ["peanuts"],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: ["okra"],
    });
    const removeRestSpy = vi
      .spyOn(api, "deleteFavoriteRestaurant")
      .mockResolvedValue();
    const removeDishSpy = vi
      .spyOn(api, "deleteFavoriteDish")
      .mockResolvedValue();
    const wipeSpy = vi.spyOn(api, "deleteTasteData").mockResolvedValue();

    renderProfilePage();

    expect(
      await screen.findByText(/personalize recommendations/i),
    ).toBeInTheDocument();
    expect(await screen.findByText("Dakshin Spice")).toBeInTheDocument();
    expect(await screen.findByText("Masala Dosa")).toBeInTheDocument();
    expect(screen.getByText(/Ordered 3 times/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Spicy" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        expect.objectContaining({ spice_level: "spicy", diet: "veg" }),
      );
    });
    expect(await screen.findByText("Preferences saved")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Remove Dakshin Spice" }));
    await waitFor(() => expect(removeRestSpy).toHaveBeenCalledWith(11));

    fireEvent.click(screen.getByRole("button", { name: "Remove Masala Dosa" }));
    await waitFor(() => expect(removeDishSpy).toHaveBeenCalledWith(22));

    fireEvent.click(
      screen.getByRole("button", { name: "Delete my taste data" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    await waitFor(() => expect(wipeSpy).toHaveBeenCalledTimes(1));
  });
});
