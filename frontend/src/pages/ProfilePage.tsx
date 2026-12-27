import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import type {
  AllergyType,
  DietType,
  PreferenceData,
  SpiceLevel,
} from "../api";
import { PracticeBanner } from "../components/PracticeBanner";
import {
  Banner,
  Button,
  EmptyState,
  Field,
  Money,
  PageHeader,
  Panel,
  Sheet,
  Skeleton,
  Tabs,
  TextInput,
} from "../components/ui";
import {
  useDeleteTasteData,
  useFavoriteDishes,
  useFavoriteRestaurants,
  usePreferences,
  useRemoveFavoriteDish,
  useRemoveFavoriteRestaurant,
  useUpdatePreferences,
} from "../hooks/useTasteProfile";
import {
  fromPreferenceData,
  normalizeList,
  paiseToWholeRupees,
  parseAndValidateBudget,
  preferencesEqual,
  type NormalizedPreferences,
} from "./profilePreferences";

const DIET_OPTIONS: { value: DietType; label: string }[] = [
  { value: "veg", label: "Veg" },
  { value: "non_veg", label: "Non-veg" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "vegan", label: "Vegan" },
  { value: "jain", label: "Jain" },
];

const ALLERGY_OPTIONS: { value: AllergyType; label: string }[] = [
  { value: "peanuts", label: "Peanuts" },
  { value: "tree_nuts", label: "Tree nuts" },
  { value: "dairy", label: "Dairy" },
  { value: "eggs", label: "Eggs" },
  { value: "gluten", label: "Gluten" },
  { value: "soy", label: "Soy" },
  { value: "fish", label: "Fish" },
  { value: "shellfish", label: "Shellfish" },
  { value: "sesame", label: "Sesame" },
  { value: "mustard", label: "Mustard" },
  { value: "sulfites", label: "Sulfites" },
];

const SPICE_OPTIONS: { value: SpiceLevel; label: string }[] = [
  { value: "mild", label: "Mild" },
  { value: "medium", label: "Medium" },
  { value: "spicy", label: "Spicy" },
  { value: "extra_spicy", label: "Extra spicy" },
];

const CUISINE_OPTIONS: { value: string; label: string }[] = [
  { value: "south indian", label: "South Indian" },
  { value: "north indian", label: "North Indian" },
  { value: "hyderabadi", label: "Hyderabadi" },
  { value: "chettinad", label: "Chettinad" },
  { value: "mughlai", label: "Mughlai" },
  { value: "chinese", label: "Chinese" },
  { value: "continental", label: "Continental" },
  { value: "street food", label: "Street food" },
  { value: "bakery", label: "Bakery" },
  { value: "beverages", label: "Beverages" },
];

const BUDGET_PRESETS: {
  id: string;
  label: string;
  minPaise: number | null;
  maxPaise: number | null;
}[] = [
  { id: "under_200", label: "Under ₹200", minPaise: 0, maxPaise: 20000 },
  { id: "200_400", label: "₹200–₹400", minPaise: 20000, maxPaise: 40000 },
  { id: "400_700", label: "₹400–₹700", minPaise: 40000, maxPaise: 70000 },
  { id: "700_plus", label: "₹700+", minPaise: 70000, maxPaise: 200000 },
];

const DISLIKE_PATTERN = /^[a-z0-9][a-z0-9\s-]{0,29}$/;
const SAVE_REASON_ID = "taste-save-reason";

const EMPTY_PREFERENCE_DATA: PreferenceData = {
  user_id: 0,
  diet: null,
  allergies: [],
  spice_level: null,
  cuisines: [],
  dislikes: [],
  budget_min_paise: null,
  budget_max_paise: null,
};

interface ProfilePageProps {
  right?: ReactNode;
  headerRight?: ReactNode;
  onBack?: () => void;
  onBackToVoice?: () => void;
  onNavigateHistory?: () => void;
}

function chipClasses(selected: boolean): string {
  return [
    "inline-flex min-h-9 items-center justify-center rounded-pill border px-4 text-sm font-medium transition-colors",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    selected
      ? "border-ink bg-ink text-bg"
      : "border-line bg-surface text-ink hover:bg-bg",
  ].join(" ");
}

function segmentClasses(selected: boolean): string {
  return [
    "flex-1 min-h-10 rounded-field px-3 text-sm font-medium transition-colors",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    selected ? "bg-ink text-bg" : "text-ink-soft hover:text-ink",
  ].join(" ");
}

export function ProfilePage({
  right,
  headerRight,
  onBack,
  onBackToVoice,
  onNavigateHistory,
}: ProfilePageProps) {
  const resolvedRight = right ?? headerRight;
  const handleBack = onBack ?? onBackToVoice ?? (() => {});
  const prefQuery = usePreferences();
  const restaurantsQuery = useFavoriteRestaurants();
  const dishesQuery = useFavoriteDishes();

  const updatePref = useUpdatePreferences();
  const removeRestaurant = useRemoveFavoriteRestaurant();
  const removeDish = useRemoveFavoriteDish();
  const wipeTasteData = useDeleteTasteData();

  const [diet, setDiet] = useState<DietType | null>(null);
  const [allergies, setAllergies] = useState<AllergyType[]>([]);
  const [spiceLevel, setSpiceLevel] = useState<SpiceLevel | null>(null);
  const [cuisines, setCuisines] = useState<string[]>([]);
  const [dislikes, setDislikes] = useState<string[]>([]);
  const [dislikeInput, setDislikeInput] = useState("");
  const [dislikeError, setDislikeError] = useState<string | null>(null);
  const [budgetMinRupees, setBudgetMinRupees] = useState("");
  const [budgetMaxRupees, setBudgetMaxRupees] = useState("");
  const [budgetError, setBudgetError] = useState<string | null>(null);

  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [confirmWipeOpen, setConfirmWipeOpen] = useState(false);
  const [baseline, setBaseline] = useState<NormalizedPreferences | null>(null);
  const initializedUserIdRef = useRef<number | null>(null);
  const latestFormRef = useRef<NormalizedPreferences | null>(null);

  const applyPreferences = useCallback((p: PreferenceData) => {
    setDiet(p.diet ?? null);
    setAllergies(p.allergies);
    setSpiceLevel(p.spice_level ?? null);
    setCuisines(p.cuisines);
    setDislikes(p.dislikes);
    setDislikeInput("");
    setDislikeError(null);
    setBudgetMinRupees(
      p.budget_min_paise != null ? String(Math.round(p.budget_min_paise / 100)) : "",
    );
    setBudgetMaxRupees(
      p.budget_max_paise != null ? String(Math.round(p.budget_max_paise / 100)) : "",
    );
    setBudgetError(null);
    setBaseline(fromPreferenceData(p));
  }, []);

  useEffect(() => {
    const p: PreferenceData | undefined = prefQuery.data;
    if (!p || initializedUserIdRef.current === p.user_id) return;
    initializedUserIdRef.current = p.user_id;
    applyPreferences(p);
  }, [applyPreferences, prefQuery.data]);

  const clearSaveFeedback = () => {
    setSaveMessage(null);
    setSaveError(null);
  };

  const toggleAllergy = (item: AllergyType) => {
    clearSaveFeedback();
    setAllergies((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item],
    );
  };

  const toggleCuisine = (item: string) => {
    clearSaveFeedback();
    setCuisines((prev) => {
      if (prev.includes(item)) return prev.filter((c) => c !== item);
      if (prev.length >= 5) return prev;
      return [...prev, item];
    });
  };

  const handleAddDislike = () => {
    const cleaned = dislikeInput.trim().toLowerCase();
    if (!cleaned) return;
    if (!DISLIKE_PATTERN.test(cleaned)) {
      setDislikeError(
        "Use up to 30 lowercase letters, numbers, spaces, or hyphens.",
      );
      return;
    }
    if (dislikes.length >= 8) {
      setDislikeError("You can save up to 8 dislikes.");
      return;
    }
    if (!dislikes.includes(cleaned)) {
      setDislikes((prev) => [...prev, cleaned]);
    }
    setDislikeInput("");
    setDislikeError(null);
    clearSaveFeedback();
  };

  const handleRemoveDislike = (item: string) => {
    setDislikes((prev) => prev.filter((d) => d !== item));
    clearSaveFeedback();
  };

  const selectBudgetPreset = (minPaise: number | null, maxPaise: number | null) => {
    setBudgetMinRupees(minPaise != null ? String(Math.round(minPaise / 100)) : "");
    setBudgetMaxRupees(maxPaise != null ? String(Math.round(maxPaise / 100)) : "");
    setBudgetError(null);
    clearSaveFeedback();
  };

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    clearSaveFeedback();
    setBudgetError(null);

    const budgetCheck = parseAndValidateBudget(budgetMinRupees, budgetMaxRupees);
    if (budgetCheck.error) {
      setBudgetError(budgetCheck.error);
      return;
    }

    try {
      const payload = {
        diet,
        allergies,
        spice_level: spiceLevel,
        cuisines,
        dislikes,
        budget_min_paise: budgetCheck.minRupees !== null ? budgetCheck.minRupees * 100 : null,
        budget_max_paise: budgetCheck.maxRupees !== null ? budgetCheck.maxRupees * 100 : null,
      };
      const saved = await updatePref.mutateAsync(payload);
      const nextBaseline: NormalizedPreferences = saved
        ? fromPreferenceData(saved)
        : {
            diet: payload.diet ?? null,
            allergies: normalizeList(payload.allergies),
            spice_level: payload.spice_level ?? null,
            cuisines: normalizeList(payload.cuisines),
            dislikes: normalizeList(payload.dislikes),
            budget_min_rupees: paiseToWholeRupees(payload.budget_min_paise ?? null),
            budget_max_rupees: paiseToWholeRupees(payload.budget_max_paise ?? null),
          };
      setBaseline(nextBaseline);
      if (
        latestFormRef.current !== null &&
        preferencesEqual(latestFormRef.current, nextBaseline)
      ) {
        setSaveMessage("Preferences saved");
      }
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : "Unable to save preferences.",
      );
    }
  };

  const handleConfirmWipe = async () => {
    setSaveMessage(null);
    setSaveError(null);
    try {
      await wipeTasteData.mutateAsync();
      applyPreferences(EMPTY_PREFERENCE_DATA);
      setConfirmWipeOpen(false);
      setSaveMessage("Taste data deleted");
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : "Unable to delete taste data.",
      );
    }
  };

  const budgetValidation = useMemo(
    () => parseAndValidateBudget(budgetMinRupees, budgetMaxRupees),
    [budgetMinRupees, budgetMaxRupees],
  );
  const liveBudgetError = budgetError ?? budgetValidation.error;
  const currentMinPaise =
    budgetValidation.error === null && budgetValidation.minRupees !== null
      ? budgetValidation.minRupees * 100
      : null;
  const currentMaxPaise =
    budgetValidation.error === null && budgetValidation.maxRupees !== null
      ? budgetValidation.maxRupees * 100
      : null;
  const isFormInvalid =
    liveBudgetError !== null || dislikeError !== null;

  const currentNormalized = useMemo<NormalizedPreferences | null>(
    () =>
      budgetValidation.error === null
        ? {
            diet: diet ?? null,
            allergies: normalizeList(allergies),
            spice_level: spiceLevel ?? null,
            cuisines: normalizeList(cuisines),
            dislikes: normalizeList(dislikes),
            budget_min_rupees: budgetValidation.minRupees,
            budget_max_rupees: budgetValidation.maxRupees,
          }
        : null,
    [diet, allergies, spiceLevel, cuisines, dislikes, budgetValidation],
  );

  useEffect(() => {
    latestFormRef.current = currentNormalized;
  }, [currentNormalized]);

  const isDirty =
    baseline !== null &&
    currentNormalized !== null &&
    !preferencesEqual(currentNormalized, baseline);

  const isSaveDisabled = !isDirty || updatePref.isPending || isFormInvalid;
  const saveReason = updatePref.isPending
    ? null
    : isFormInvalid
      ? "Fix the highlighted fields to save"
      : !isDirty
        ? "No changes to save"
        : null;

  return (
    <div className="min-h-screen overflow-x-clip bg-bg text-ink">
      <PracticeBanner />

      <div className="mx-auto flex max-w-page flex-col gap-6 px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-3 sm:px-8">
        <PageHeader
          onBack={handleBack}
          backLabel="Back to voice"
          right={resolvedRight}
        />

        {onNavigateHistory && (
          <div className="md:hidden">
            <Tabs
              aria-label="Account sections"
              fullWidth
              value="profile"
              onValueChange={(id) => {
                if (id === "history") onNavigateHistory();
              }}
              items={[
                { id: "profile", label: "Taste profile" },
                { id: "history", label: "Order history" },
              ]}
            />
          </div>
        )}

        <main className="mx-auto flex w-full max-w-2xl flex-col gap-8">
          <div className="space-y-1">
            <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
              Taste profile
            </h1>
            <p className="text-sm text-ink-soft">
              Your diet, allergies, dislikes, taste preferences, and saved favorites
              are stored to personalize recommendations. You can edit or delete them
              anytime.
            </p>
          </div>

        {prefQuery.isLoading ? (
          <div className="flex flex-col gap-4" aria-label="Loading taste profile">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        ) : prefQuery.isError ? (
          <Banner variant="alert">
            <div className="flex items-center justify-between gap-4">
              <span>
                {prefQuery.error instanceof Error
                  ? prefQuery.error.message
                  : "Unable to load taste preferences."}
              </span>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void prefQuery.refetch()}
              >
                Retry
              </Button>
            </div>
          </Banner>
        ) : (
          <form onSubmit={(e) => void handleSave(e)} className="flex flex-col gap-6">
            <section className="flex flex-col gap-2">
              <h2 className="text-base font-semibold text-ink">Diet</h2>
              <div className="flex flex-wrap gap-2" role="group" aria-label="Diet">
                {DIET_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={diet === opt.value}
                    onClick={() => {
                      clearSaveFeedback();
                      setDiet((prev) => (prev === opt.value ? null : opt.value));
                    }}
                    className={chipClasses(diet === opt.value)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </section>

            <section className="flex flex-col gap-2">
              <h2 className="text-base font-semibold text-ink">Allergies</h2>
              <div
                className="flex flex-wrap gap-2"
                role="group"
                aria-label="Allergies"
              >
                {ALLERGY_OPTIONS.map((opt) => {
                  const selected = allergies.includes(opt.value);
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => toggleAllergy(opt.value)}
                      className={chipClasses(selected)}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </section>

            <section className="flex flex-col gap-2">
              <h2 className="text-base font-semibold text-ink">Spice level</h2>
              <div
                className="flex rounded-field border border-line bg-surface p-1"
                role="group"
                aria-label="Spice level"
              >
                {SPICE_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={spiceLevel === opt.value}
                    onClick={() => {
                      clearSaveFeedback();
                      setSpiceLevel((prev) =>
                        prev === opt.value ? null : opt.value,
                      );
                    }}
                    className={segmentClasses(spiceLevel === opt.value)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </section>

            <section className="flex flex-col gap-2">
              <div className="flex items-baseline justify-between">
                <h2 className="text-base font-semibold text-ink">Cuisines</h2>
                <span className="text-xs text-ink-soft">
                  {cuisines.length} / 5 selected
                </span>
              </div>
              <div
                className="flex flex-wrap gap-2"
                role="group"
                aria-label="Cuisines"
              >
                {CUISINE_OPTIONS.map((opt) => {
                  const selected = cuisines.includes(opt.value);
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => toggleCuisine(opt.value)}
                      className={chipClasses(selected)}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </section>

            <section className="flex flex-col gap-3">
              <h2 className="text-base font-semibold text-ink">
                Budget per order
              </h2>
              <div
                className="flex flex-wrap rounded-field border border-line bg-surface p-1"
                role="group"
                aria-label="Budget presets"
              >
                {BUDGET_PRESETS.map((preset) => {
                  const selected =
                    currentMinPaise === preset.minPaise &&
                    currentMaxPaise === preset.maxPaise;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      aria-pressed={selected}
                      onClick={() =>
                        selectBudgetPreset(preset.minPaise, preset.maxPaise)
                      }
                      className={segmentClasses(selected)}
                    >
                      {preset.label}
                    </button>
                  );
                })}
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Minimum (₹)" error={liveBudgetError ?? undefined}>
                  <TextInput
                    type="number"
                    min={0}
                    max={50000}
                    inputMode="numeric"
                    value={budgetMinRupees}
                    onChange={(e) => {
                      setBudgetMinRupees(e.target.value);
                      setBudgetError(null);
                      clearSaveFeedback();
                    }}
                    placeholder="e.g. 200"
                  />
                </Field>
                <Field label="Maximum (₹)">
                  <TextInput
                    type="number"
                    min={0}
                    max={50000}
                    inputMode="numeric"
                    value={budgetMaxRupees}
                    onChange={(e) => {
                      setBudgetMaxRupees(e.target.value);
                      setBudgetError(null);
                      clearSaveFeedback();
                    }}
                    placeholder="e.g. 500"
                  />
                </Field>
              </div>
            </section>

            <section className="flex flex-col gap-3">
              <div className="flex items-baseline justify-between">
                <h2 className="text-base font-semibold text-ink">Dislikes</h2>
                <span className="text-xs text-ink-soft">
                  {dislikes.length} / 8 saved
                </span>
              </div>
              <div className="flex gap-2">
                <div className="flex-1">
                  <Field
                    label="Add an ingredient or dish to avoid"
                    error={dislikeError ?? undefined}
                  >
                    <TextInput
                      value={dislikeInput}
                      maxLength={30}
                      onChange={(e) => {
                        setDislikeInput(e.target.value);
                        setDislikeError(null);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          handleAddDislike();
                        }
                      }}
                      placeholder="e.g. mushrooms"
                    />
                  </Field>
                </div>
                <div className="self-end">
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={handleAddDislike}
                    className="h-12"
                  >
                    Add
                  </Button>
                </div>
              </div>
              {dislikes.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {dislikes.map((item) => (
                    <button
                      key={item}
                      type="button"
                      onClick={() => handleRemoveDislike(item)}
                      aria-label={`Remove dislike ${item}`}
                      className={chipClasses(true)}
                    >
                      <span>{item}</span>
                      <span className="ml-2 text-xs" aria-hidden="true">
                        ×
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </section>

            {saveError && <Banner variant="alert">{saveError}</Banner>}

            <div className="flex flex-col gap-2">
              {saveReason && (
                <p id={SAVE_REASON_ID} className="text-sm text-ink-soft">
                  {saveReason}
                </p>
              )}
              <div className="flex items-center gap-4">
                <Button
                  type="submit"
                  disabled={isSaveDisabled}
                  aria-disabled={isSaveDisabled}
                  aria-describedby={saveReason ? SAVE_REASON_ID : undefined}
                >
                  {updatePref.isPending ? "Saving..." : "Save preferences"}
                </Button>
                <span
                  aria-live="polite"
                  className="text-sm font-medium text-ink-soft"
                >
                  {saveMessage ?? ""}
                </span>
              </div>
            </div>
          </form>
        )}

        <Panel className="flex flex-col gap-4">
          <h2 className="text-lg font-semibold text-ink">
            Favorite restaurants
          </h2>
          {restaurantsQuery.isLoading ? (
            <Skeleton className="h-12 w-full" />
          ) : restaurantsQuery.isError ? (
            <Banner variant="alert">
              Unable to load favorite restaurants.
            </Banner>
          ) : !restaurantsQuery.data || restaurantsQuery.data.length === 0 ? (
            <EmptyState
              title="No favorite restaurants yet"
              description="Restaurants you save or favorite will appear here."
            />
          ) : (
            <ul className="divide-y divide-line">
              {restaurantsQuery.data.map((rest) => (
                <li
                  key={rest.id}
                  className="flex items-center justify-between gap-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-ink">{rest.name}</p>
                    <p className="text-xs text-ink-soft">
                      {rest.provider === "ZOMATO" ? "Zomato" : "Swiggy"}
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={removeRestaurant.isPending}
                    onClick={() => void removeRestaurant.mutateAsync(rest.id)}
                    aria-label={`Remove ${rest.name}`}
                  >
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="flex flex-col gap-4">
          <h2 className="text-lg font-semibold text-ink">Favorite dishes</h2>
          {dishesQuery.isLoading ? (
            <Skeleton className="h-12 w-full" />
          ) : dishesQuery.isError ? (
            <Banner variant="alert">Unable to load favorite dishes.</Banner>
          ) : !dishesQuery.data || dishesQuery.data.length === 0 ? (
            <EmptyState
              title="No favorite dishes yet"
              description="Dishes from your completed orders and favorites will appear here."
            />
          ) : (
            <ul className="divide-y divide-line">
              {dishesQuery.data.map((dish) => (
                <li
                  key={dish.id}
                  className="flex items-center justify-between gap-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-ink">{dish.name}</p>
                    <p className="text-xs text-ink-soft">
                      <Money paise={dish.price_paise} />
                      {dish.order_count > 0
                        ? ` · Ordered ${dish.order_count} ${dish.order_count === 1 ? "time" : "times"}`
                        : ""}
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={removeDish.isPending}
                    onClick={() => void removeDish.mutateAsync(dish.id)}
                    aria-label={`Remove ${dish.name}`}
                  >
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <section className="border-t border-line pt-6">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-ink">
                Delete my taste data
              </h2>
              <p className="text-sm text-ink-soft">
                Permanently clears your saved preferences, allergies, dislikes,
                and favorite restaurants and dishes.
              </p>
            </div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => setConfirmWipeOpen(true)}
              className="shrink-0 text-alert"
            >
              Delete my taste data
            </Button>
          </div>
        </section>
      </main>

      <Sheet
        open={confirmWipeOpen}
        onClose={() => {
          if (!wipeTasteData.isPending) setConfirmWipeOpen(false);
        }}
        title="Delete my taste data"
      >
        <div className="flex flex-col gap-4">
          <p className="text-sm text-ink-soft">
            This will permanently delete your diet, allergies, spice level,
            cuisines, budget, dislikes, and all favorite restaurants and dishes.
            Your past order history will stay intact.
          </p>
          <div className="flex justify-end gap-3">
            <Button
              type="button"
              variant="secondary"
              disabled={wipeTasteData.isPending}
              onClick={() => setConfirmWipeOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={wipeTasteData.isPending}
              onClick={() => void handleConfirmWipe()}
            >
              {wipeTasteData.isPending ? "Deleting..." : "Confirm delete"}
            </Button>
          </div>
        </div>
      </Sheet>
      </div>
    </div>
  );
}
