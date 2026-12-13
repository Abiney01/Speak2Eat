import type { DietType, PreferenceData, SpiceLevel } from "../api";

export const MAX_BUDGET_RUPEES = 50_000;

export interface NormalizedPreferences {
  diet: DietType | null;
  allergies: string[];
  spice_level: SpiceLevel | null;
  cuisines: string[];
  dislikes: string[];
  budget_min_rupees: number | null;
  budget_max_rupees: number | null;
}

export interface BudgetValidationResult {
  minRupees: number | null;
  maxRupees: number | null;
  error: string | null;
}

export function normalizeList(items: readonly string[]): string[] {
  return Array.from(
    new Set(items.map((item) => item.trim().toLowerCase()).filter(Boolean)),
  ).sort();
}

export function paiseToWholeRupees(paise: number | null | undefined): number | null {
  return paise != null ? Math.round(paise / 100) : null;
}

export function parseAndValidateBudget(
  minRaw: string,
  maxRaw: string,
): BudgetValidationResult {
  const parseOne = (raw: string): number | null | "invalid" => {
    const trimmed = raw.trim();
    if (!trimmed) return null;
    if (!/^\d+$/.test(trimmed)) return "invalid";
    const parsed = Number.parseInt(trimmed, 10);
    if (!Number.isSafeInteger(parsed) || parsed < 0 || parsed > MAX_BUDGET_RUPEES) {
      return "invalid";
    }
    return parsed;
  };

  const minRupees = parseOne(minRaw);
  const maxRupees = parseOne(maxRaw);

  if (minRupees === "invalid" || maxRupees === "invalid") {
    return {
      minRupees: null,
      maxRupees: null,
      error: "Budget must be a whole number in rupees (0 to 50000).",
    };
  }
  if (minRupees !== null && maxRupees !== null && maxRupees < minRupees) {
    return {
      minRupees: null,
      maxRupees: null,
      error: "Maximum budget must be at least minimum budget.",
    };
  }
  return { minRupees, maxRupees, error: null };
}

export function fromPreferenceData(p: PreferenceData): NormalizedPreferences {
  return {
    diet: p.diet ?? null,
    allergies: normalizeList(p.allergies),
    spice_level: p.spice_level ?? null,
    cuisines: normalizeList(p.cuisines),
    dislikes: normalizeList(p.dislikes),
    budget_min_rupees: paiseToWholeRupees(p.budget_min_paise ?? null),
    budget_max_rupees: paiseToWholeRupees(p.budget_max_paise ?? null),
  };
}

export function preferencesEqual(
  a: NormalizedPreferences,
  b: NormalizedPreferences,
): boolean {
  if (
    a.diet !== b.diet ||
    a.spice_level !== b.spice_level ||
    a.budget_min_rupees !== b.budget_min_rupees ||
    a.budget_max_rupees !== b.budget_max_rupees
  ) {
    return false;
  }
  const sameList = (x: string[], y: string[]) =>
    x.length === y.length && x.every((val, idx) => val === y[idx]);
  return (
    sameList(a.allergies, b.allergies) &&
    sameList(a.cuisines, b.cuisines) &&
    sameList(a.dislikes, b.dislikes)
  );
}
