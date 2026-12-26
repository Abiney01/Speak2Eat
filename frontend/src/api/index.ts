/** Barrel re-exports for the Speak2Eat API client. */

export { ApiError } from "./client";
export {
  deleteMyData,
  fetchCurrentUser,
  loginUser,
  logoutUser,
  registerUser,
  type AuthUser,
} from "./auth";
export { fetchLiveKitToken, releaseLiveKitSession } from "./livekit";
export {
  connectOperator,
  disconnectOperator,
  fetchOperators,
  type OperatorProvider,
  type OperatorStatus,
} from "./operators";
export {
  createAddress,
  fetchAddresses,
  fetchProfile,
  updateAddress,
  updateProfile,
  type AddressCreatePayload,
  type DeliveryAddress,
  type ProfileUpdatePayload,
  type UserProfile,
} from "./profile";
export {
  fetchHeaderInsight,
  parseHeaderInsightResponse,
  type HeaderInsightCardData,
  type HeaderInsightResponse,
} from "./headerInsight";
export {
  fetchOrders,
  parseOrderListResponse,
  type OrderItemRecord,
  type OrderListResponse,
  type OrderRecord,
} from "./orders";
export {
  deleteFavoriteDish,
  deleteFavoriteRestaurant,
  deleteTasteData,
  fetchFavoriteDishes,
  fetchFavoriteRestaurants,
  fetchPreferences,
  updatePreferences,
  type AllergyType,
  type DietType,
  type FavoriteDish,
  type FavoriteRestaurant,
  type PreferenceData,
  type PreferenceUpdatePayload,
  type SpiceLevel,
} from "./preferences";
