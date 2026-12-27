/** User taste preferences and favorites API calls. */

import { API_BASE_URL, ApiError, JSON_CSRF_HEADERS, readErrorMessage } from "./client";

export type DietType = "veg" | "non_veg" | "eggetarian" | "vegan" | "jain";
export type SpiceLevel = "mild" | "medium" | "spicy" | "extra_spicy";
export type AllergyType =
  | "peanuts"
  | "tree_nuts"
  | "dairy"
  | "eggs"
  | "gluten"
  | "soy"
  | "fish"
  | "shellfish"
  | "sesame"
  | "mustard"
  | "sulfites";

export interface PreferenceData {
  user_id: number;
  cuisines: string[];
  spice_level: SpiceLevel | null;
  diet: DietType | null;
  allergies: AllergyType[];
  budget_min_paise: number | null;
  budget_max_paise: number | null;
  dislikes: string[];
  updated_at?: string | null;
}

export interface PreferenceUpdatePayload {
  cuisines?: string[];
  spice_level?: SpiceLevel | null;
  diet?: DietType | null;
  allergies?: AllergyType[];
  budget_min_paise?: number | null;
  budget_max_paise?: number | null;
  dislikes?: string[];
}

export interface FavoriteRestaurant {
  id: number;
  provider: string;
  restaurant_id: string;
  name: string;
  created_at: string;
}

export interface FavoriteDish {
  id: number;
  provider: string;
  restaurant_id: string;
  item_id: string;
  name: string;
  price_paise: number;
  last_ordered_at: string | null;
  order_count: number;
  created_at: string;
}

export async function fetchPreferences(): Promise<PreferenceData> {
  const response = await fetch(`${API_BASE_URL}/api/preferences`, {
    method: "GET",
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load taste preferences."),
      response.status,
    );
  }
  return (await response.json()) as PreferenceData;
}

export async function updatePreferences(
  payload: PreferenceUpdatePayload,
): Promise<PreferenceData> {
  const response = await fetch(`${API_BASE_URL}/api/preferences`, {
    method: "PUT",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to save taste preferences."),
      response.status,
    );
  }
  return (await response.json()) as PreferenceData;
}

export async function fetchFavoriteRestaurants(): Promise<FavoriteRestaurant[]> {
  const response = await fetch(`${API_BASE_URL}/api/favorites/restaurants`, {
    method: "GET",
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load favorite restaurants."),
      response.status,
    );
  }
  return (await response.json()) as FavoriteRestaurant[];
}

export async function deleteFavoriteRestaurant(favoriteId: number): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/api/favorites/restaurants/${favoriteId}`,
    {
      method: "DELETE",
      credentials: "include",
      headers: JSON_CSRF_HEADERS,
    },
  );
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to remove favorite restaurant."),
      response.status,
    );
  }
}

export async function fetchFavoriteDishes(): Promise<FavoriteDish[]> {
  const response = await fetch(`${API_BASE_URL}/api/favorites/dishes`, {
    method: "GET",
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to load favorite dishes."),
      response.status,
    );
  }
  return (await response.json()) as FavoriteDish[];
}

export async function deleteFavoriteDish(favoriteId: number): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/api/favorites/dishes/${favoriteId}`,
    {
      method: "DELETE",
      credentials: "include",
      headers: JSON_CSRF_HEADERS,
    },
  );
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to remove favorite dish."),
      response.status,
    );
  }
}

export async function deleteTasteData(): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/me/taste-data`, {
    method: "DELETE",
    credentials: "include",
    headers: JSON_CSRF_HEADERS,
  });
  if (!response.ok) {
    throw new ApiError(
      await readErrorMessage(response, "Unable to delete taste data."),
      response.status,
    );
  }
}
