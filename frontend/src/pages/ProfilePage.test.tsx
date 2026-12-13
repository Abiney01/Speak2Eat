import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { PREFERENCES_QUERY_KEY } from "../hooks/useTasteProfile";
import { ProfilePage } from "./ProfilePage";
import {
  fromPreferenceData,
  normalizeList,
  preferencesEqual,
} from "./profilePreferences";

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

  it("disables Save preferences with aria-disabled and shows No changes to save when form matches baseline", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["hyderabadi", "south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: ["peanuts", "dairy"],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: ["okra", "mushrooms"],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    expect(saveBtn).toBeDisabled();
    expect(saveBtn).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText("No changes to save")).toBeInTheDocument();

    // Leading zero in numeric budget still matches baseline (200)
    const minInput = screen.getByLabelText("Minimum (₹)");
    fireEvent.change(minInput, { target: { value: "0200" } });
    expect(saveBtn).toBeDisabled();
    expect(saveBtn).toHaveAttribute("aria-disabled", "true");

    // Reordering chips (remove and re-add in different order) still matches baseline
    fireEvent.click(screen.getByRole("button", { name: "South Indian" }));
    expect(saveBtn).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "South Indian" }));
    expect(saveBtn).toBeDisabled();
  });

  it("enables Save on a real change and disables again when reverted to baseline", async () => {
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
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    expect(saveBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    expect(saveBtn).toBeEnabled();
    expect(saveBtn).toHaveAttribute("aria-disabled", "false");
    expect(screen.queryByText("No changes to save")).not.toBeInTheDocument();

    // Revert back to medium
    fireEvent.click(screen.getByRole("button", { name: "Medium" }));
    expect(saveBtn).toBeDisabled();
    expect(saveBtn).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText("No changes to save")).toBeInTheDocument();
  });

  it("shows live budget validation errors and disables Save for non-numeric, max below min, and over limit", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    const minInput = screen.getByLabelText("Minimum (₹)");
    const maxInput = screen.getByLabelText("Maximum (₹)");

    // 1. Non-numeric and scientific notation ("1e3")
    fireEvent.change(minInput, { target: { value: "12.5" } });
    expect(saveBtn).toBeDisabled();
    expect(
      screen.getByText("Budget must be a whole number in rupees (0 to 50000)."),
    ).toBeInTheDocument();
    expect(screen.getByText("Fix the highlighted fields to save")).toBeInTheDocument();
    expect(saveBtn).toHaveAccessibleDescription("Fix the highlighted fields to save");

    fireEvent.change(minInput, { target: { value: "1e3" } });
    expect(saveBtn).toBeDisabled();
    expect(
      screen.getByText("Budget must be a whole number in rupees (0 to 50000)."),
    ).toBeInTheDocument();
    expect(saveBtn).toHaveAccessibleDescription("Fix the highlighted fields to save");

    // 2. Max below min
    fireEvent.change(minInput, { target: { value: "500" } });
    fireEvent.change(maxInput, { target: { value: "400" } });
    expect(saveBtn).toBeDisabled();
    expect(
      screen.getByText("Maximum budget must be at least minimum budget."),
    ).toBeInTheDocument();
    expect(saveBtn).toHaveAccessibleDescription("Fix the highlighted fields to save");

    // 3. Over the limit (> 50000)
    fireEvent.change(minInput, { target: { value: "200" } });
    fireEvent.change(maxInput, { target: { value: "50001" } });
    expect(saveBtn).toBeDisabled();
    expect(
      screen.getByText("Budget must be a whole number in rupees (0 to 50000)."),
    ).toBeInTheDocument();
    expect(saveBtn).toHaveAccessibleDescription("Fix the highlighted fields to save");
  });

  it("disables Save while saving", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    let resolveSave!: (value: api.PreferenceData) => void;
    vi.spyOn(api, "updatePreferences").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    expect(saveBtn).toBeEnabled();

    fireEvent.click(saveBtn);
    const savingBtn = await screen.findByRole("button", { name: "Saving..." });
    expect(savingBtn).toBeDisabled();
    expect(savingBtn).toHaveAttribute("aria-disabled", "true");

    resolveSave({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "spicy",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });

    expect(await screen.findByText("Preferences saved")).toBeInTheDocument();
  });

  it("resets baseline after successful save and clears saveMessage on next change", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    vi.spyOn(api, "updatePreferences").mockResolvedValueOnce({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "spicy",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    fireEvent.click(saveBtn);

    expect(await screen.findByText("Preferences saved")).toBeInTheDocument();
    expect(saveBtn).toBeDisabled();
    expect(screen.getByText("No changes to save")).toBeInTheDocument();

    // First change after save clears saveMessage
    fireEvent.click(screen.getByRole("button", { name: "Vegan" }));
    expect(screen.queryByText("Preferences saved")).not.toBeInTheDocument();
    expect(saveBtn).toBeEnabled();
  });

  it("keeps Save enabled after a failed save and clears saveError on next change", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    vi.spyOn(api, "updatePreferences").mockRejectedValueOnce(new Error("Save failed"));

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    fireEvent.click(saveBtn);

    expect(await screen.findByText("Save failed")).toBeInTheDocument();
    expect(saveBtn).toBeEnabled();

    // First change after failed save clears saveError
    fireEvent.click(screen.getByRole("button", { name: "Vegan" }));
    expect(screen.queryByText("Save failed")).not.toBeInTheDocument();
    expect(saveBtn).toBeEnabled();
  });

  it("preserves edits made while saving and does not overwrite them when query data updates", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    let resolveSave!: (value: api.PreferenceData) => void;
    vi.spyOn(api, "updatePreferences").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    fireEvent.click(saveBtn);
    await screen.findByRole("button", { name: "Saving..." });

    // Edit diet while save is in-flight
    fireEvent.click(screen.getByRole("button", { name: "Vegan" }));

    resolveSave({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "spicy",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });

    // In-flight edit ("Vegan") must remain selected, dirty, and NOT show "Preferences saved"
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Saving..." })).not.toBeInTheDocument();
    });
    expect(screen.queryByText("Preferences saved")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Vegan" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(saveBtn).toBeEnabled();
  });

  it("falls back to submitted payload for baseline when mutation returns nothing", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    vi.spyOn(api, "updatePreferences").mockResolvedValueOnce(
      undefined as unknown as api.PreferenceData,
    );

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    fireEvent.click(saveBtn);

    expect(await screen.findByText("Preferences saved")).toBeInTheDocument();
    expect(saveBtn).toBeDisabled();
    expect(screen.getByText("No changes to save")).toBeInTheDocument();
  });

  it("Enter in the dislike input only adds a chip and does not submit the form", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: [],
      spice_level: null,
      diet: null,
      allergies: [],
      budget_min_paise: null,
      budget_max_paise: null,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);
    const updateSpy = vi.spyOn(api, "updatePreferences");

    renderProfilePage();

    const dislikeInput = await screen.findByLabelText(
      "Add an ingredient or dish to avoid",
    );
    fireEvent.change(dislikeInput, { target: { value: "Mushrooms" } });
    fireEvent.keyDown(dislikeInput, { key: "Enter", code: "Enter" });

    expect(
      await screen.findByRole("button", { name: "Remove dislike mushrooms" }),
    ).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it("loads stored 15050 paise with Save disabled (whole-rupee comparison)", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: [],
      spice_level: null,
      diet: null,
      allergies: [],
      budget_min_paise: 15050,
      budget_max_paise: null,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    expect(screen.getByLabelText("Minimum (₹)")).toHaveValue(151);
    expect(saveBtn).toBeDisabled();
    expect(screen.getByText("No changes to save")).toBeInTheDocument();
  });

  it("leaves edits untouched on failed wipe and does not overwrite edits on a later query update", async () => {
    const fetchPrefSpy = vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);
    vi.spyOn(api, "deleteTasteData").mockRejectedValueOnce(new Error("Wipe failed"));

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <ProfilePage onBackToVoice={() => {}} />
      </QueryClientProvider>,
    );

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    expect(saveBtn).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "Delete my taste data" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));

    expect(await screen.findByText("Wipe failed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Spicy" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(saveBtn).toBeEnabled();

    // A later query refetch/update must not overwrite the user's unsaved edit ("Spicy")
    fetchPrefSpy.mockResolvedValueOnce({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "mild",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    await queryClient.invalidateQueries({ queryKey: PREFERENCES_QUERY_KEY });
    await waitFor(() => {
      expect(fetchPrefSpy).toHaveBeenCalledTimes(2);
      expect(
        queryClient.getQueryData<api.PreferenceData>(PREFERENCES_QUERY_KEY)
          ?.spice_level,
      ).toBe("mild");
    });
    await act(async () => {});
    expect(screen.getByRole("button", { name: "Spicy" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(saveBtn).toBeEnabled();
  });

  it("skips Preferences saved when a mid-save edit makes the form invalid", async () => {
    vi.spyOn(api, "fetchPreferences").mockResolvedValue({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    let resolveSave!: (value: api.PreferenceData) => void;
    vi.spyOn(api, "updatePreferences").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );

    renderProfilePage();

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    fireEvent.click(saveBtn);
    await screen.findByRole("button", { name: "Saving..." });

    // Make budget invalid while save is in-flight
    fireEvent.change(screen.getByLabelText("Minimum (₹)"), {
      target: { value: "60000" },
    });

    resolveSave({
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "spicy",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Saving..." })).not.toBeInTheDocument();
    });
    expect(screen.queryByText("Preferences saved")).not.toBeInTheDocument();
    expect(saveBtn).toBeDisabled();
    expect(screen.getByText("Fix the highlighted fields to save")).toBeInTheDocument();
  });

  it("re-initialises form and baseline when prefQuery.data.user_id changes", async () => {
    const fetchPrefSpy = vi
      .spyOn(api, "fetchPreferences")
      .mockResolvedValueOnce({
        user_id: 1,
        cuisines: ["south indian"],
        spice_level: "medium",
        diet: "veg",
        allergies: [],
        budget_min_paise: 20000,
        budget_max_paise: 40000,
        dislikes: [],
      })
      .mockResolvedValueOnce({
        user_id: 2,
        cuisines: ["chinese"],
        spice_level: "extra_spicy",
        diet: "vegan",
        allergies: [],
        budget_min_paise: 10000,
        budget_max_paise: 30000,
        dislikes: [],
      });
    vi.spyOn(api, "fetchFavoriteRestaurants").mockResolvedValue([]);
    vi.spyOn(api, "fetchFavoriteDishes").mockResolvedValue([]);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <ProfilePage onBackToVoice={() => {}} />
      </QueryClientProvider>,
    );

    const saveBtn = await screen.findByRole("button", { name: "Save preferences" });
    fireEvent.click(screen.getByRole("button", { name: "Spicy" }));
    expect(saveBtn).toBeEnabled();

    await queryClient.invalidateQueries({ queryKey: PREFERENCES_QUERY_KEY });
    await waitFor(() => expect(fetchPrefSpy).toHaveBeenCalledTimes(2));

    expect(
      await screen.findByRole("button", { name: "Extra spicy" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Vegan" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(saveBtn).toBeDisabled();
    expect(screen.getByText("No changes to save")).toBeInTheDocument();
  });
});

describe("normalizeList and preferencesEqual", () => {
  it("normalizes order, case, whitespace, and duplicates", () => {
    expect(normalizeList(["  South Indian ", "hyderabadi", "SOUTH INDIAN", "", "  "])).toEqual([
      "hyderabadi",
      "south indian",
    ]);
  });

  it("compares normalized preferences across order, case, whitespace, duplicates, and null vs undefined", () => {
    const a = fromPreferenceData({
      user_id: 1,
      diet: undefined as unknown as null,
      spice_level: undefined as unknown as null,
      allergies: ["peanuts", "dairy"],
      cuisines: ["  South Indian ", "hyderabadi", "HYDERABADI"],
      dislikes: [" Okra", "okra "],
      budget_min_paise: undefined as unknown as null,
      budget_max_paise: 15050,
    });
    const b = fromPreferenceData({
      user_id: 1,
      diet: null,
      spice_level: null,
      allergies: ["dairy", "peanuts"],
      cuisines: ["hyderabadi", "south indian"],
      dislikes: ["okra"],
      budget_min_paise: null,
      budget_max_paise: 15100,
    });
    expect(preferencesEqual(a, b)).toBe(true);
  });
});
