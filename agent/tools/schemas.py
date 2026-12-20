"""Strict Pydantic argument schemas and allowlist constants for model tools."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from memory import ALLOWED_CUISINES
from untrusted import sanitize_untrusted_text

MAX_QUANTITY_PER_ITEM = 10
MAX_ITEMS_PER_CART = 15
MAX_TOOL_CALLS_PER_TURN = 5

ALLOWED_DIET_VALUES = frozenset({"veg", "non_veg", "eggetarian", "vegan", "jain"})
ALLOWED_SPICE_VALUES = frozenset({"mild", "medium", "spicy", "extra_spicy"})
ALLOWED_ALLERGY_VALUES = frozenset(
    {
        "peanuts",
        "tree_nuts",
        "dairy",
        "eggs",
        "gluten",
        "soy",
        "shellfish",
        "sesame",
        "mustard",
        "sulfites",
    }
)
ALLOWED_MOOD_VALUES = frozenset(
    {"comfort", "light", "spicy_craving", "celebrate", "quick", "healthy"}
)
_DISLIKE_VALUE_RE = re.compile(r"^[a-z0-9][a-z0-9\s-]{0,29}$")

ALLOWED_MODEL_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "remove_from_cart",
        "set_cart_item_quantity",
        "get_cart",
        "request_checkout",
        "get_recommendations",
        "get_usual_order",
        "get_past_orders",
        "get_pairings",
        "save_favorite",
        "set_preference",
    }
)


def _normalize_quantity(value: Any) -> int:
    if value is None:
        return 1
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("quantity must be an integer")
    if value <= 0:
        raise ValueError("quantity must be positive")
    if value > MAX_QUANTITY_PER_ITEM:
        raise ValueError(f"quantity cannot exceed {MAX_QUANTITY_PER_ITEM}")
    return value


class _StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchRestaurantsArgs(_StrictArgs):
    query: str = Field(min_length=1, max_length=60)
    cuisine: str | None = Field(default=None, min_length=1, max_length=24)


class GetMenuArgs(_StrictArgs):
    restaurant_id: str = Field(min_length=1, max_length=120)


class CartItemAddArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=120)
    quantity: int = 1

    @field_validator("quantity", mode="before")
    @classmethod
    def _check_qty(cls, value: Any) -> int:
        return _normalize_quantity(value)


class CartItemRemoveArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=120)


class CartItemSetArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=120)
    quantity: int

    @field_validator("quantity", mode="before")
    @classmethod
    def _check_qty(cls, value: Any) -> int:
        return _normalize_quantity(value)


class EmptyArgs(_StrictArgs):
    pass


class GetRecommendationsArgs(_StrictArgs):
    mood: Literal["comfort", "light", "spicy_craving", "celebrate", "quick", "healthy"] | None = None
    restaurant_id: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("mood", mode="before")
    @classmethod
    def _clean_mood(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError("mood must be a string")
        cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
        if not cleaned:
            return None
        if cleaned not in ALLOWED_MOOD_VALUES:
            raise ValueError(f"mood must be one of {sorted(ALLOWED_MOOD_VALUES)}")
        return cleaned


class GetUsualOrderArgs(_StrictArgs):
    restaurant_name: str | None = Field(default=None, min_length=1, max_length=120)


class GetPastOrdersArgs(_StrictArgs):
    restaurant_name: str | None = Field(default=None, min_length=1, max_length=120)


class GetPairingsArgs(_StrictArgs):
    item_id: str = Field(min_length=1, max_length=120)


class SaveFavoriteArgs(_StrictArgs):
    kind: Literal["dish", "restaurant"]
    id: str = Field(min_length=1, max_length=120)

    @field_validator("kind", mode="before")
    @classmethod
    def _clean_kind(cls, value: Any) -> Any:
        if not isinstance(value, str):
            raise TypeError("kind must be a string")
        return value.strip().lower()


class SetPreferenceArgs(_StrictArgs):
    field: Literal[
        "diet",
        "spice_level",
        "allergies",
        "cuisines",
        "budget_min_paise",
        "budget_max_paise",
        "budget_max_inr",
        "dislikes",
    ]
    value: str = Field(min_length=1, max_length=120)
    action: Literal["add", "remove"] = "add"
    confirmed: bool = False

    @field_validator("field", mode="before")
    @classmethod
    def _clean_field(cls, value: Any) -> Any:
        if not isinstance(value, str):
            raise TypeError("field must be a string")
        return value.strip().lower().replace("-", "_").replace(" ", "_")

    @field_validator("action", mode="before")
    @classmethod
    def _clean_action(cls, value: Any) -> Any:
        if value is None:
            return "add"
        if not isinstance(value, str):
            raise TypeError("action must be a string")
        return value.strip().lower()

    @model_validator(mode="after")
    def _validate_field_value(self) -> SetPreferenceArgs:
        raw = self.value.strip()
        if self.field == "diet":
            norm = raw.lower().replace("-", "_").replace(" ", "_")
            if norm not in ALLOWED_DIET_VALUES:
                raise ValueError(f"diet must be one of {sorted(ALLOWED_DIET_VALUES)}")
            self.value = norm
        elif self.field == "spice_level":
            norm = raw.lower().replace("-", "_").replace(" ", "_")
            if norm not in ALLOWED_SPICE_VALUES:
                raise ValueError(f"spice_level must be one of {sorted(ALLOWED_SPICE_VALUES)}")
            self.value = norm
        elif self.field == "allergies":
            parts = [p.strip().lower().replace("-", "_").replace(" ", "_") for p in raw.split(",") if p.strip()]
            if not parts or any(p not in ALLOWED_ALLERGY_VALUES for p in parts):
                raise ValueError(f"allergies must be from {sorted(ALLOWED_ALLERGY_VALUES)}")
            self.value = ",".join(dict.fromkeys(parts))
        elif self.field == "cuisines":
            parts = [p.strip().lower() for p in raw.split(",") if p.strip()]
            if not parts or any(p not in ALLOWED_CUISINES for p in parts):
                raise ValueError(f"cuisines must be from {sorted(ALLOWED_CUISINES)}")
            self.value = ",".join(dict.fromkeys(parts))
        elif self.field in {"budget_min_paise", "budget_max_paise"}:
            if not raw.isdigit():
                raise ValueError(f"{self.field} must be a non-negative integer")
            amount = int(raw)
            if amount < 0 or amount > 5_000_000:
                raise ValueError(f"{self.field} must be between 0 and 5000000")
            self.value = str(amount)
        elif self.field == "budget_max_inr":
            if not raw.isdigit():
                raise ValueError("budget_max_inr must be a positive integer")
            amount = int(raw)
            if amount <= 0 or amount > 50_000:
                raise ValueError("budget_max_inr must be between 1 and 50000")
            self.value = str(amount)
        elif self.field == "dislikes":
            parts = [p.strip().lower() for p in raw.split(",") if p.strip()]
            if not parts:
                raise ValueError("dislikes must not be empty")
            cleaned_parts: list[str] = []
            for p in parts:
                cleaned, flagged = sanitize_untrusted_text(p, field="dislikes", max_length=30)
                norm = cleaned.lower().strip()
                if flagged or not _DISLIKE_VALUE_RE.fullmatch(norm):
                    raise ValueError("dislikes entry contains invalid or unsafe text")
                if norm not in cleaned_parts:
                    cleaned_parts.append(norm)
            self.value = ",".join(cleaned_parts)
        return self


_TOOL_SCHEMAS: dict[str, type[_StrictArgs]] = {
    "search_restaurants": SearchRestaurantsArgs,
    "get_menu": GetMenuArgs,
    "add_to_cart": CartItemAddArgs,
    "remove_from_cart": CartItemRemoveArgs,
    "set_cart_item_quantity": CartItemSetArgs,
    "get_cart": EmptyArgs,
    "request_checkout": EmptyArgs,
    "get_recommendations": GetRecommendationsArgs,
    "get_usual_order": GetUsualOrderArgs,
    "get_past_orders": GetPastOrdersArgs,
    "get_pairings": GetPairingsArgs,
    "save_favorite": SaveFavoriteArgs,
    "set_preference": SetPreferenceArgs,
}
