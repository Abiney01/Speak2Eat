import { useQuery } from "@tanstack/react-query";
import { fetchProfile, type UserProfile } from "../api";

export const PROFILE_QUERY_KEY = ["me", "profile"] as const;

export function useProfile() {
  return useQuery<UserProfile>({
    queryKey: PROFILE_QUERY_KEY,
    queryFn: fetchProfile,
  });
}
