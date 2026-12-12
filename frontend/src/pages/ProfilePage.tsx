import { useState, type FormEvent, type ReactNode } from "react";
import { PracticeBanner } from "../components/PracticeBanner";
import {
  Banner,
  Button,
  Chip,
  Field,
  Icon,
  IconTile,
  PageHeader,
  Panel,
  Select,
  Skeleton,
  Tabs,
  TextInput,
  useToast,
} from "../components/ui";
import { usePreferences, useUpdatePreferences } from "../hooks/usePreferences";

const DISLIKE_RE = /^[a-z0-9][a-z0-9\s-]{0,29}$/;
const MAX_CUISINES = 5;
const MAX_DISLIKES = 8;
const MAX_FAVOURITES = 5;

const CUISINE_OPTIONS = [
  "south indian",
  "north indian",
  "hyderabadi",
  "chettinad",
  "mughlai",
  "chinese",
  "continental",
  "street food",
  "bakery",
  "beverages",
];

function formatLabel(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

interface ProfilePageProps {
  right?: ReactNode;
  onBack: () => void;
  onNavigateHistory: () => void;
}

export function ProfilePage({
  right,
  onBack,
  onNavigateHistory,
}: ProfilePageProps) {
  const { showToast } = useToast();
  const { data: prefs, isLoading, isError, refetch } = usePreferences();
  const updatePrefsMutation = useUpdatePreferences();

  const [diet, setDiet] = useState<string | null>(null);
  const [allergy, setAllergy] = useState<string>("none");
  const [spiceLevel, setSpiceLevel] = useState<string | null>(null);
  const [cuisines, setCuisines] = useState<string[] | null>(null);
  const [budget, setBudget] = useState<string | null>(null);
  const [dislikes, setDislikes] = useState<string[] | null>(null);
  const [favourites, setFavourites] = useState<string[]>([]);

  const [cuisineSelect, setCuisineSelect] = useState("");
  const [dislikeInput, setDislikeInput] = useState("");
  const [dislikeError, setDislikeError] = useState<string | null>(null);
  const [favouriteInput, setFavouriteInput] = useState("");
  const [favouriteError, setFavouriteError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const activeDiet = diet ?? prefs?.diet ?? "";
  const activeSpice = spiceLevel ?? prefs?.spice_level ?? "";
  const activeCuisines = cuisines ?? prefs?.cuisines ?? [];
  const activeBudget =
    budget ?? (prefs?.budget != null ? String(prefs.budget) : "");
  const activeDislikes = dislikes ?? prefs?.dislikes ?? [];

  const handleAddCuisine = (nextCuisine: string) => {
    setCuisineSelect("");
    if (!nextCuisine) return;
    if (activeCuisines.includes(nextCuisine)) return;
    if (activeCuisines.length >= MAX_CUISINES) return;
    setCuisines([...activeCuisines, nextCuisine]);
    setSaveMessage(null);
  };

  const handleAddDislike = () => {
    const normalized = dislikeInput.trim().toLowerCase();
    setDislikeError(null);
    if (!normalized) return;
    if (!DISLIKE_RE.test(normalized)) {
      setDislikeError(
        "Use 1–30 lowercase letters, numbers, spaces, or hyphens.",
      );
      return;
    }
    if (activeDislikes.includes(normalized)) {
      setDislikeInput("");
      return;
    }
    if (activeDislikes.length >= MAX_DISLIKES) {
      setDislikeError(`You can add up to ${MAX_DISLIKES} dislikes.`);
      return;
    }
    setDislikes([...activeDislikes, normalized]);
    setDislikeInput("");
    setSaveMessage(null);
  };

  const handleAddFavourite = () => {
    const normalized = favouriteInput.trim().toLowerCase();
    setFavouriteError(null);
    if (!normalized) return;
    if (!DISLIKE_RE.test(normalized)) {
      setFavouriteError(
        "Use 1–30 lowercase letters, numbers, spaces, or hyphens.",
      );
      return;
    }
    if (favourites.includes(normalized)) {
      setFavouriteInput("");
      return;
    }
    if (favourites.length >= MAX_FAVOURITES) {
      setFavouriteError(`You can add up to ${MAX_FAVOURITES} favourites.`);
      return;
    }
    setFavourites([...favourites, normalized]);
    setFavouriteInput("");
    setSaveMessage(null);
  };

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaveMessage(null);
    setSaveError(null);
    try {
      await updatePrefsMutation.mutateAsync({
        diet: activeDiet || null,
        spice_level: activeSpice || null,
        cuisines: activeCuisines,
        budget: activeBudget ? Number(activeBudget) : null,
        dislikes: activeDislikes,
      });
      setSaveMessage("Preferences saved");
      showToast("Preferences saved.");
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : "Unable to save preferences.",
      );
    }
  };

  const handleDeleteTasteData = async () => {
    setSaveMessage(null);
    setSaveError(null);
    try {
      await updatePrefsMutation.mutateAsync({
        diet: null,
        spice_level: null,
        cuisines: [],
        budget: null,
        dislikes: [],
      });
      setDiet("");
      setAllergy("none");
      setSpiceLevel("");
      setCuisines([]);
      setBudget("");
      setDislikes([]);
      setFavourites([]);
      setSaveMessage("Preferences saved");
      showToast("Taste data cleared.");
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : "Unable to delete taste data.",
      );
    }
  };

  return (
    <div className="min-h-screen overflow-x-clip bg-bg text-ink">
      <PracticeBanner />

        <div className="mx-auto flex max-w-page flex-col gap-6 px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-3 sm:px-8">
          <PageHeader onBack={onBack} backLabel="Back to home" right={right} />

          <div className="md:hidden">
            <Tabs
              aria-label="Account sections"
              fullWidth
              value="profile"
              onValueChange={(id) => {
                if (id === "history") onNavigateHistory();
              }}
              items={[
                { id: "profile", label: "Profile" },
                { id: "history", label: "Order history" },
              ]}
            />
          </div>

          <div className="grid grid-cols-1 gap-8 md:grid-cols-[220px_1fr] md:items-start">
            <nav aria-label="Account sections" className="hidden md:block">
              <ul className="flex flex-col gap-1">
                <li>
                  <a
                    href="/profile"
                    aria-current="page"
                    className="flex min-h-11 items-center rounded-field bg-tint px-3.5 text-sm font-semibold text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
                  >
                    Profile
                  </a>
                </li>
                <li>
                  <a
                    href="/history"
                    onClick={(e) => {
                      e.preventDefault();
                      onNavigateHistory();
                    }}
                    className="flex min-h-11 items-center rounded-field px-3.5 text-sm font-medium text-ink-soft transition-colors hover:bg-tint/50 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
                  >
                    Order history
                  </a>
                </li>
              </ul>
            </nav>

            <main className="flex flex-col gap-6">
              <div className="space-y-1">
                <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
                  Your taste profile
                </h1>
                <p className="text-sm text-ink-soft">
                  Help us understand what you like to eat.
                </p>
              </div>

              <div aria-live="polite" className="sr-only">
                {saveMessage ?? ""}
              </div>

              {saveMessage && <Banner variant="info">{saveMessage}</Banner>}
              {saveError && <Banner variant="alert">{saveError}</Banner>}

              {isLoading ? (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <Skeleton label="Loading preferences" className="h-32 rounded-panel" />
                  <Skeleton className="h-32 rounded-panel" />
                  <Skeleton className="h-32 rounded-panel" />
                  <Skeleton className="h-32 rounded-panel" />
                </div>
              ) : isError ? (
                <Banner
                  variant="alert"
                  action={
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void refetch()}
                    >
                      Retry
                    </Button>
                  }
                >
                  Unable to load taste profile.
                </Banner>
              ) : (
                <form
                  onSubmit={(e) => void handleSave(e)}
                  className="flex flex-col gap-6"
                >
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    <Panel className="flex flex-col gap-3">
                      <div className="flex items-center gap-3">
                        <IconTile variant="tint">
                          <Icon size="sm">
                            <svg viewBox="0 0 20 20" fill="none">
                              <path
                                d="M16 4C10.5 4 6.5 7.5 6.5 13c0 1.2.2 2.2.7 3.2 1 .4 2 .7 3.2.7 5.5 0 9.6-4.2 9.6-9.7 0-1.1-.3-2.2-.7-3.2Z"
                                stroke="currentColor"
                                strokeWidth="1.5"
                                strokeLinejoin="round"
                              />
                            </svg>
                          </Icon>
                        </IconTile>
                        <span className="text-base font-semibold text-ink">
                          Diet
                        </span>
                      </div>
                      <Field label="Dietary preference">
                        <Select
                          value={activeDiet}
                          onChange={(e) => {
                            setDiet(e.target.value);
                            setSaveMessage(null);
                          }}
                        >
                          <option value="">No preference</option>
                          <option value="veg">Vegetarian</option>
                          <option value="non_veg">Non-vegetarian</option>
                          <option value="eggetarian">Eggetarian</option>
                          <option value="vegan">Vegan</option>
                          <option value="jain">Jain</option>
                        </Select>
                      </Field>
                    </Panel>

                    <Panel className="flex flex-col gap-3">
                      <div className="flex items-center gap-3">
                        <IconTile variant="tint">
                          <Icon size="sm">
                            <svg viewBox="0 0 20 20" fill="none">
                              <path
                                d="M10 3.5 17 16H3L10 3.5Z"
                                stroke="currentColor"
                                strokeWidth="1.5"
                                strokeLinejoin="round"
                              />
                              <path
                                d="M10 8.5v3.5M10 14h.01"
                                stroke="currentColor"
                                strokeWidth="1.6"
                                strokeLinecap="round"
                              />
                            </svg>
                          </Icon>
                        </IconTile>
                        <span className="text-base font-semibold text-ink">
                          Allergies
                        </span>
                      </div>
                      <Field label="Allergy note">
                        <Select
                          value={allergy}
                          onChange={(e) => {
                            setAllergy(e.target.value);
                            setSaveMessage(null);
                          }}
                        >
                          <option value="none">None</option>
                          <option value="nuts">Nuts &amp; peanuts</option>
                          <option value="dairy">Dairy</option>
                          <option value="gluten">Gluten</option>
                          <option value="shellfish">Shellfish</option>
                        </Select>
                      </Field>
                    </Panel>

                    <Panel className="flex flex-col gap-3">
                      <div className="flex items-center gap-3">
                        <IconTile variant="tint">
                          <Icon size="sm">
                            <svg viewBox="0 0 20 20" fill="none">
                              <path
                                d="M10 3c2 3 4.5 5 4.5 8.5a4.5 4.5 0 1 1-9 0C5.5 9 7 7 8 5.5c.5 1.5 1.5 2 2 2.5 0-2 0-3.5 0-5Z"
                                stroke="currentColor"
                                strokeWidth="1.5"
                                strokeLinejoin="round"
                              />
                            </svg>
                          </Icon>
                        </IconTile>
                        <span className="text-base font-semibold text-ink">
                          Spice level
                        </span>
                      </div>
                      <Field label="Preferred spice">
                        <Select
                          value={activeSpice}
                          onChange={(e) => {
                            setSpiceLevel(e.target.value);
                            setSaveMessage(null);
                          }}
                        >
                          <option value="">No preference</option>
                          <option value="mild">Mild</option>
                          <option value="medium">Medium</option>
                          <option value="spicy">Spicy</option>
                          <option value="extra_spicy">Extra spicy</option>
                        </Select>
                      </Field>
                    </Panel>

                    <Panel className="flex flex-col gap-3">
                      <div className="flex items-center gap-3">
                        <IconTile variant="tint">
                          <Icon size="sm">
                            <svg viewBox="0 0 20 20" fill="none">
                              <circle
                                cx="10"
                                cy="10"
                                r="7"
                                stroke="currentColor"
                                strokeWidth="1.5"
                              />
                              <path
                                d="M10 6v8M7.5 8.5c0-1 1.1-1.5 2.5-1.5s2.5.5 2.5 1.5-1.1 1.5-2.5 1.5-2.5.5-2.5 1.5 1.1 1.5 2.5 1.5 2.5-.5 2.5-1.5"
                                stroke="currentColor"
                                strokeWidth="1.4"
                                strokeLinecap="round"
                              />
                            </svg>
                          </Icon>
                        </IconTile>
                        <span className="text-base font-semibold text-ink">
                          Budget per meal
                        </span>
                      </div>
                      <Field label="Target budget">
                        <Select
                          value={activeBudget}
                          onChange={(e) => {
                            setBudget(e.target.value);
                            setSaveMessage(null);
                          }}
                        >
                          <option value="">No limit</option>
                          <option value="200">Under ₹200</option>
                          <option value="400">Under ₹400</option>
                          <option value="700">Under ₹700</option>
                          <option value="1000">Under ₹1,000</option>
                        </Select>
                      </Field>
                    </Panel>

                    <Panel className="flex flex-col gap-3">
                      <div className="flex items-center gap-3">
                        <IconTile variant="tint">
                          <Icon size="sm">
                            <svg viewBox="0 0 20 20" fill="none">
                              <path
                                d="M4 11h12a6 6 0 0 1-12 0ZM3 11h14"
                                stroke="currentColor"
                                strokeWidth="1.5"
                                strokeLinecap="round"
                              />
                            </svg>
                          </Icon>
                        </IconTile>
                        <span className="text-base font-semibold text-ink">
                          Preferred cuisines
                        </span>
                      </div>
                      <Field
                        label="Add cuisine"
                        hint={`Up to ${MAX_CUISINES} cuisines`}
                      >
                        <Select
                          value={cuisineSelect}
                          disabled={activeCuisines.length >= MAX_CUISINES}
                          onChange={(e) => handleAddCuisine(e.target.value)}
                        >
                          <option value="">Choose a cuisine</option>
                          {CUISINE_OPTIONS.filter(
                            (c) => !activeCuisines.includes(c),
                          ).map((c) => (
                            <option key={c} value={c}>
                              {formatLabel(c)}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      {activeCuisines.length > 0 && (
                        <div className="flex flex-wrap gap-2">
                          {activeCuisines.map((c) => (
                            <Chip
                              key={c}
                              onRemove={() => {
                                setCuisines(
                                  activeCuisines.filter((item) => item !== c),
                                );
                                setSaveMessage(null);
                              }}
                            >
                              {formatLabel(c)}
                            </Chip>
                          ))}
                        </div>
                      )}
                    </Panel>

                    <Panel className="flex flex-col gap-3">
                      <div className="flex items-center gap-3">
                        <IconTile variant="alert">
                          <Icon size="sm">
                            <svg viewBox="0 0 20 20" fill="none">
                              <circle
                                cx="10"
                                cy="10"
                                r="7"
                                stroke="currentColor"
                                strokeWidth="1.5"
                              />
                              <path
                                d="m6.5 6.5 7 7"
                                stroke="currentColor"
                                strokeWidth="1.5"
                                strokeLinecap="round"
                              />
                            </svg>
                          </Icon>
                        </IconTile>
                        <span className="text-base font-semibold text-ink">
                          Dislikes
                        </span>
                      </div>
                      <Field
                        label="Add dislike"
                        hint={`Up to ${MAX_DISLIKES} items`}
                        error={dislikeError ?? undefined}
                      >
                        <div className="flex gap-2">
                          <TextInput
                            value={dislikeInput}
                            onChange={(e) => setDislikeInput(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                handleAddDislike();
                              }
                            }}
                            placeholder="e.g. mushrooms"
                          />
                          <Button
                            variant="secondary"
                            size="md"
                            onClick={handleAddDislike}
                          >
                            Add
                          </Button>
                        </div>
                      </Field>
                      {activeDislikes.length > 0 && (
                        <div className="flex flex-wrap gap-2">
                          {activeDislikes.map((d) => (
                            <Chip
                              key={d}
                              onRemove={() => {
                                setDislikes(
                                  activeDislikes.filter((item) => item !== d),
                                );
                                setSaveMessage(null);
                              }}
                            >
                              {formatLabel(d)}
                            </Chip>
                          ))}
                        </div>
                      )}
                    </Panel>

                    <Panel className="flex flex-col gap-3 md:col-span-2">
                      <div className="flex items-center gap-3">
                        <IconTile variant="tint">
                          <Icon size="sm">
                            <svg viewBox="0 0 20 20" fill="none">
                              <path
                                d="M10 16.5s-6-3.7-6-8a3.5 3.5 0 0 1 6-2.4A3.5 3.5 0 0 1 16 8.5c0 4.3-6 8-6 8Z"
                                stroke="currentColor"
                                strokeWidth="1.5"
                                strokeLinejoin="round"
                              />
                            </svg>
                          </Icon>
                        </IconTile>
                        <span className="text-base font-semibold text-ink">
                          Favourites
                        </span>
                      </div>
                      <Field
                        label="Add favourite dish"
                        hint={`Up to ${MAX_FAVOURITES} dishes`}
                        error={favouriteError ?? undefined}
                      >
                        <div className="flex gap-2">
                          <TextInput
                            value={favouriteInput}
                            onChange={(e) => setFavouriteInput(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                handleAddFavourite();
                              }
                            }}
                            placeholder="e.g. masala dosa"
                          />
                          <Button
                            variant="secondary"
                            size="md"
                            onClick={handleAddFavourite}
                          >
                            Add
                          </Button>
                        </div>
                      </Field>
                      {favourites.length > 0 && (
                        <div className="flex flex-wrap gap-2">
                          {favourites.map((fav) => (
                            <Chip
                              key={fav}
                              onRemove={() => {
                                setFavourites(
                                  favourites.filter((item) => item !== fav),
                                );
                                setSaveMessage(null);
                              }}
                            >
                              {formatLabel(fav)}
                            </Chip>
                          ))}
                        </div>
                      )}
                    </Panel>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
                    <Button
                      type="button"
                      variant="danger"
                      size="md"
                      disabled={updatePrefsMutation.isPending}
                      onClick={() => void handleDeleteTasteData()}
                    >
                      <Icon size="sm">
                        <svg viewBox="0 0 20 20" fill="none">
                          <path
                            d="M4.5 6h11M8 6V4.5a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1V6m-6 0 .8 9.5a1 1 0 0 0 1 .9h4.4a1 1 0 0 0 1-.9L14 6"
                            stroke="currentColor"
                            strokeWidth="1.5"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                      </Icon>
                      Delete my taste data
                    </Button>

                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      loading={updatePrefsMutation.isPending}
                    >
                      Save changes
                    </Button>
                  </div>
                </form>
              )}
            </main>
          </div>
        </div>
    </div>
  );
}
