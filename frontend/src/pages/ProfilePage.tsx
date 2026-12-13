import { useState, type FormEvent, type ReactNode } from "react";
import { PracticeBanner } from "../components/PracticeBanner";
import {
  AlertTriangleIcon,
  BanCircleIcon,
  Banner,
  BowlIcon,
  Button,
  Chip,
  Field,
  FlameIcon,
  HeartIcon,
  Icon,
  IconTile,
  LeafIcon,
  PageHeader,
  Panel,
  RupeeCircleIcon,
  Select,
  Skeleton,
  Tabs,
  TextInput,
  TrashIcon,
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

type TagAddResult =
  | { status: "empty" }
  | { status: "duplicate" }
  | { status: "error"; message: string }
  | { status: "added"; next: string[] };

function addTagValue(
  raw: string,
  existing: string[],
  max: number,
  noun: string,
): TagAddResult {
  const normalized = raw.trim().toLowerCase();
  if (!normalized) return { status: "empty" };
  if (!DISLIKE_RE.test(normalized)) {
    return {
      status: "error",
      message: "Use 1–30 lowercase letters, numbers, spaces, or hyphens.",
    };
  }
  if (existing.includes(normalized)) {
    return { status: "duplicate" };
  }
  if (existing.length >= max) {
    return { status: "error", message: `You can add up to ${max} ${noun}.` };
  }
  return { status: "added", next: [...existing, normalized] };
}

function PreferenceCard({
  title,
  icon,
  iconVariant = "tint",
  className,
  children,
}: {
  title: string;
  icon: ReactNode;
  iconVariant?: "tint" | "alert";
  className?: string;
  children: ReactNode;
}) {
  return (
    <Panel
      className={["flex flex-col gap-3", className].filter(Boolean).join(" ")}
    >
      <div className="flex items-center gap-3">
        <IconTile variant={iconVariant}>
          <Icon size="sm">{icon}</Icon>
        </IconTile>
        <span className="text-base font-semibold text-ink">{title}</span>
      </div>
      {children}
    </Panel>
  );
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
    setDislikeError(null);
    const result = addTagValue(dislikeInput, activeDislikes, MAX_DISLIKES, "dislikes");
    if (result.status === "error") {
      setDislikeError(result.message);
      return;
    }
    if (result.status === "duplicate") {
      setDislikeInput("");
      return;
    }
    if (result.status === "added") {
      setDislikes(result.next);
      setDislikeInput("");
      setSaveMessage(null);
    }
  };

  const handleAddFavourite = () => {
    setFavouriteError(null);
    const result = addTagValue(favouriteInput, favourites, MAX_FAVOURITES, "favourites");
    if (result.status === "error") {
      setFavouriteError(result.message);
      return;
    }
    if (result.status === "duplicate") {
      setFavouriteInput("");
      return;
    }
    if (result.status === "added") {
      setFavourites(result.next);
      setFavouriteInput("");
      setSaveMessage(null);
    }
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
                    className="flex min-h-11 items-center rounded-field px-3.5 text-sm font-medium text-ink-soft transition-colors motion-reduce:transition-none hover:bg-tint/50 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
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
                    <PreferenceCard
                      title="Diet"
                      icon={<LeafIcon />}
                    >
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
                    </PreferenceCard>

                    <PreferenceCard
                      title="Allergies"
                      icon={<AlertTriangleIcon />}
                    >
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
                    </PreferenceCard>

                    <PreferenceCard
                      title="Spice level"
                      icon={<FlameIcon />}
                    >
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
                    </PreferenceCard>

                    <PreferenceCard
                      title="Budget per meal"
                      icon={<RupeeCircleIcon />}
                    >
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
                    </PreferenceCard>

                    <PreferenceCard
                      title="Preferred cuisines"
                      icon={<BowlIcon />}
                    >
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
                    </PreferenceCard>

                    <PreferenceCard
                      title="Dislikes"
                      iconVariant="alert"
                      icon={<BanCircleIcon />}
                    >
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
                    </PreferenceCard>

                    <PreferenceCard
                      title="Favourites"
                      className="md:col-span-2"
                      icon={<HeartIcon />}
                    >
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
                    </PreferenceCard>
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
                        <TrashIcon />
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
