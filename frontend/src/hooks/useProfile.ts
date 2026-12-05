import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createAddress,
  fetchAddresses,
  fetchProfile,
  updateAddress,
  updateProfile,
  type AddressCreatePayload,
  type DeliveryAddress,
  type ProfileUpdatePayload,
  type UserProfile,
} from "../api";

export const PROFILE_QUERY_KEY = ["me", "profile"] as const;
export const ADDRESSES_QUERY_KEY = ["me", "addresses"] as const;

export function useProfile() {
  return useQuery<UserProfile>({
    queryKey: PROFILE_QUERY_KEY,
    queryFn: fetchProfile,
  });
}

export function useUpdateProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ProfileUpdatePayload) => updateProfile(payload),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: PROFILE_QUERY_KEY });
    },
  });
}

export function useAddresses() {
  return useQuery<DeliveryAddress[]>({
    queryKey: ADDRESSES_QUERY_KEY,
    queryFn: fetchAddresses,
  });
}

export function useCreateAddress() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: AddressCreatePayload) => createAddress(payload),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ADDRESSES_QUERY_KEY });
    },
  });
}

export function useSetDefaultAddress() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (addressId: number) =>
      updateAddress(addressId, { is_default: true }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ADDRESSES_QUERY_KEY });
    },
  });
}
