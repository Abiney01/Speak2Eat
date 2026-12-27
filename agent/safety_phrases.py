"""Deterministic allergy and dislike phrase detection on user transcripts."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from recommender import TasteProfile

_ALLERGY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "peanuts",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:peanuts?|groundnuts?|moongphali)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "tree_nuts",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:tree\s+nuts?|nuts?|cashews?|almonds?|pistachios?|walnuts?|badam|kaju)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "dairy",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|intolerant\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:dairy|milk|lactose)\b|\blactose\s+intolerant\b",
            re.IGNORECASE,
        ),
    ),
    (
        "eggs",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?eggs?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "gluten",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|intolerant\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:gluten|wheat)\b|\bgluten\s+(?:free|intolerant)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "soy",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:soy|soya|soybeans?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "fish",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:fish|meen|nethili|vanjaram|pomfret|tuna|salmon|mackerel|sardines?|anchov(?:y|ies)|surmai|bangda|rohu|katla|hilsa)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "shellfish",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:shellfish|prawns?|shrimp|crab|lobster)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sesame",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:sesame|til|tahini)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "mustard",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:mustard|sarson)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sulfites",
        re.compile(
            r"\b(?:allergic\s+to|allergy\s+to|can'?t\s+have|cannot\s+have|avoid|no)\s+(?:any\s+)?(?:sulfites?|sulphites?)\b",
            re.IGNORECASE,
        ),
    ),
)

_DISLIKE_RE = re.compile(
    r"\b(?:i\s+(?:don'?t|do\s+not)\s+like|i\s+hate|i\s+dislike|not\s+a\s+fan\s+of)\s+([a-z][a-z\s-]{1,25}?)(?:[.,!?;]|$|\s+(?:and|or|but|please|so)\b)",
    re.IGNORECASE,
)

_DISLIKE_STOPWORDS = frozenset({"it", "that", "this", "them", "food", "anything", "something"})


@dataclass(frozen=True)
class DetectedSafetyPrefs:
    """Allergies and dislikes detected deterministically from a user transcript."""

    allergies: tuple[str, ...] = ()
    dislikes: tuple[str, ...] = ()


def detect_allergies_and_dislikes(transcript: str) -> DetectedSafetyPrefs:
    """Extract canonical allergies and simple dislike terms from a user utterance."""
    if not isinstance(transcript, str) or not transcript.strip():
        return DetectedSafetyPrefs()

    found_allergies: list[str] = []
    for canonical, pattern in _ALLERGY_PATTERNS:
        if pattern.search(transcript) and canonical not in found_allergies:
            found_allergies.append(canonical)

    found_dislikes: list[str] = []
    for match in _DISLIKE_RE.finditer(transcript):
        candidate = " ".join(match.group(1).strip().lower().split())
        if (
            candidate
            and candidate not in _DISLIKE_STOPWORDS
            and len(candidate) <= 30
            and re.fullmatch(r"[a-z0-9][a-z0-9\s-]{0,29}", candidate)
            and candidate not in found_dislikes
        ):
            found_dislikes.append(candidate)

    return DetectedSafetyPrefs(
        allergies=tuple(found_allergies),
        dislikes=tuple(found_dislikes),
    )


def apply_detected_safety_prefs(
    profile: TasteProfile,
    transcript: str,
) -> tuple[TasteProfile, DetectedSafetyPrefs]:
    """Merge detected allergies (and dislikes) into the session TasteProfile immediately.

    Safe direction only: adds entries, never removes them, and never persists to backend.
    Persistence requires explicit read-back confirmation via set_preference.
    """
    detected = detect_allergies_and_dislikes(transcript)
    if not detected.allergies and not detected.dislikes:
        return profile, detected

    new_allergies = list(profile.allergies)
    for a in detected.allergies:
        if a not in new_allergies:
            new_allergies.append(a)

    new_dislikes = list(profile.dislikes)
    for d in detected.dislikes:
        if d not in new_dislikes:
            new_dislikes.append(d)

    updated = replace(
        profile,
        allergies=tuple(new_allergies),
        dislikes=tuple(new_dislikes),
    )
    return updated, detected
