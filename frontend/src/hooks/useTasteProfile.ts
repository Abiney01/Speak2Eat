import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteFavoriteDish,
  deleteFavoriteRestaurant,
  deleteTasteData,
  fetchFavoriteDishes,
  fetchFavoriteRestaurants,
  fetchPreferences,
  updatePreferences,
  type PreferenceUpdatePayload,
} from "../api";
import { HEADER_INSIGHT_QUERY_KEY } from "./useHeaderInsight";

export const PREFERENCES_QUERY_KEY = ["taste", "preferences"] as const;
export const FAVORITE_RESTAURANTS_QUERY_KEY = ["taste", "restaurants"] as const;
export const FAVORITE_DISHES_QUERY_KEY = ["taste", "dishes"] as const;

export function usePreferences() {
  return useQuery({
    queryKey: PREFERENCES_QUERY_KEY,
    queryFn: fetchPreferences,
  });
}

export function useUpdatePreferences() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: PreferenceUpdatePayload) => updatePreferences(payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(PREFERENCES_QUERY_KEY, updated);
      void queryClient.invalidateQueries({
        queryKey: HEADER_INSIGHT_QUERY_KEY,
      });
    },
  });
}

export function useFavoriteRestaurants() {
  return useQuery({
    queryKey: FAVORITE_RESTAURANTS_QUERY_KEY,
    queryFn: fetchFavoriteRestaurants,
  });
}

export function useRemoveFavoriteRestaurant() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (favoriteId: number) => deleteFavoriteRestaurant(favoriteId),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: FAVORITE_RESTAURANTS_QUERY_KEY,
        }),
        queryClient.invalidateQueries({
          queryKey: HEADER_INSIGHT_QUERY_KEY,
        }),
      ]);
    },
  });
}

export function useFavoriteDishes() {
  return useQuery({
    queryKey: FAVORITE_DISHES_QUERY_KEY,
    queryFn: fetchFavoriteDishes,
  });
}

export function useRemoveFavoriteDish() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (favoriteId: number) => deleteFavoriteDish(favoriteId),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: FAVORITE_DISHES_QUERY_KEY,
        }),
        queryClient.invalidateQueries({
          queryKey: HEADER_INSIGHT_QUERY_KEY,
        }),
      ]);
    },
  });
}

export function useDeleteTasteData() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: deleteTasteData,
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: PREFERENCES_QUERY_KEY }),
        queryClient.invalidateQueries({
          queryKey: FAVORITE_RESTAURANTS_QUERY_KEY,
        }),
        queryClient.invalidateQueries({ queryKey: FAVORITE_DISHES_QUERY_KEY }),
        queryClient.invalidateQueries({ queryKey: HEADER_INSIGHT_QUERY_KEY }),
      ]);
    },
  });
}
