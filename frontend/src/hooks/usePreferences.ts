import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchPreferences,
  updatePreferences,
  type PreferenceRecord,
  type PreferenceUpdatePayload,
} from "../api";

const PREFERENCES_QUERY_KEY = ["preferences"] as const;

export function usePreferences() {
  return useQuery<PreferenceRecord>({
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
    },
  });
}
