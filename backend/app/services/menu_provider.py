"""Menu provider interface backed by the shared neutral catalog (shared/mock_menu.json).

Keeps backend suggestion logic decoupled from the agent's test fixtures while
guaranteeing every suggested dish uses the same restaurant/dish IDs as MockFoodProvider.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

DEFAULT_SHARED_MENU_PATH = (
    Path(__file__).resolve().parents[3] / "shared" / "mock_menu.json"
)


@dataclass(frozen=True)
class MenuDish:
    """Normalized menu dish metadata used for safety-filtered suggestions."""

    item_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    course: str = "main"
    diet: str | None = None
    vegan: bool | None = None
    jain: bool | None = None
    allergens: frozenset[str] | None = None
    available: bool = True
    cuisines: tuple[str, ...] = field(default_factory=tuple)
    spice: str | None = None


class MenuProvider(Protocol):
    """Source of candidate menu dishes for time-slot suggestions."""

    def get_dishes(self) -> list[MenuDish]:
        """Return currently available menu dishes with optional diet/allergen metadata."""
        ...


def load_shared_menu(path: Path | None = None) -> list[MenuDish]:
    """Load dishes from shared/mock_menu.json, preserving None for unknown allergen/diet data."""
    catalog_path = path or DEFAULT_SHARED_MENU_PATH
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    dishes: list[MenuDish] = []
    for rest in raw.get("restaurants", []):
        rest_id = str(rest["id"])
        rest_name = str(rest["name"])
        rest_cuisines = tuple(
            str(c).strip().lower() for c in rest.get("cuisines", []) if str(c).strip()
        )
        for item in rest.get("items", []):
            raw_allergens = item.get("allergens")
            allergens: frozenset[str] | None = (
                frozenset(str(a).strip().lower() for a in raw_allergens if str(a).strip())
                if isinstance(raw_allergens, list)
                else None
            )
            item_cuisine = item.get("cuisine")
            cuisines = (
                (str(item_cuisine).strip().lower(),)
                if isinstance(item_cuisine, str) and item_cuisine.strip()
                else rest_cuisines
            )
            raw_diet = item.get("diet")
            diet = str(raw_diet).strip().lower() if isinstance(raw_diet, str) and raw_diet.strip() else None
            raw_vegan = item.get("vegan")
            raw_jain = item.get("jain")
            raw_spice = item.get("spice")
            dishes.append(
                MenuDish(
                    item_id=str(item["id"]),
                    name=str(item["name"]),
                    restaurant_id=rest_id,
                    restaurant_name=rest_name,
                    course=str(item.get("course") or "main").strip().lower(),
                    diet=diet,
                    vegan=raw_vegan if isinstance(raw_vegan, bool) else None,
                    jain=raw_jain if isinstance(raw_jain, bool) else None,
                    allergens=allergens,
                    available=bool(item.get("available", True)),
                    cuisines=cuisines,
                    spice=str(raw_spice).strip().lower() if isinstance(raw_spice, str) and raw_spice.strip() else None,
                )
            )
    return dishes


class SharedJsonMenuProvider:
    """Default menu provider backed by shared/mock_menu.json."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or DEFAULT_SHARED_MENU_PATH
        self._dishes: list[MenuDish] | None = None

    def get_dishes(self) -> list[MenuDish]:
        if self._dishes is None:
            self._dishes = load_shared_menu(self._path)
        return [d for d in self._dishes if d.available]


class StaticMenuProvider:
    """In-memory menu provider for unit tests."""

    def __init__(self, dishes: list[MenuDish] | None = None) -> None:
        self._dishes = list(dishes) if dishes is not None else load_shared_menu()

    def get_dishes(self) -> list[MenuDish]:
        return [d for d in self._dishes if d.available]


_menu_provider: MenuProvider = SharedJsonMenuProvider()


def get_menu_provider() -> MenuProvider:
    """Return the active menu provider."""
    return _menu_provider


def set_menu_provider(provider: MenuProvider) -> None:
    """Swap the active menu provider (used by tests or future live integrations)."""
    global _menu_provider
    _menu_provider = provider
