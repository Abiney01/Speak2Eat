"""Typed structured memory schema and validator (no raw free-text summaries)."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from untrusted import sanitize_untrusted_text, wrap_untrusted_text

ALLOWED_CUISINES = frozenset(
    {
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
    }
)

SpiceLevel = Literal["mild", "medium", "spicy", "extra_spicy"]
DietType = Literal["veg", "non_veg", "eggetarian", "vegan", "jain"]
BudgetBand = Literal["under_200", "200_to_400", "400_to_700", "above_700"]

_DISLIKE_RE = re.compile(r"^[a-z0-9][a-z0-9\s-]{0,29}$")
_PAIRING_RE = re.compile(r"^[a-z0-9][a-z0-9\s,&+-]{0,39}$")


def _validate_bounded_list(
    items: list[str],
    *,
    max_items: int,
    max_len: int,
    pattern: re.Pattern[str],
    field_name: str,
) -> list[str]:
    if len(items) > max_items:
        raise ValueError(f"{field_name} exceeds max count of {max_items}")
    validated: list[str] = []
    for raw in items:
        if not isinstance(raw, str):
            raise TypeError(f"{field_name} entries must be strings")
        cleaned, flagged = sanitize_untrusted_text(
            raw, field=field_name, max_length=max_len + 1
        )
        if flagged:
            raise ValueError(f"{field_name} entry flagged as unsafe")
        normalized = cleaned.lower().strip()
        if not normalized or len(normalized) > max_len or not pattern.match(normalized):
            raise ValueError(f"{field_name} entry does not match allowed pattern")
        validated.append(normalized)
    return validated


class StructuredMemory(BaseModel):
    """Strictly typed user taste profile fed into the prompt builder."""

    model_config = ConfigDict(extra="forbid")

    cuisines: list[str] = Field(default_factory=list, max_length=5)
    spice_level: SpiceLevel | None = None
    diet: DietType | None = None
    budget_band: BudgetBand | None = None
    dislikes: list[str] = Field(default_factory=list, max_length=8)
    usual_pairings: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("cuisines")
    @classmethod
    def _validate_cuisines(cls, value: list[str]) -> list[str]:
        if len(value) > 5:
            raise ValueError("cuisines exceeds max count of 5")
        out: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise TypeError("cuisine must be a string")
            cleaned, flagged = sanitize_untrusted_text(
                item, field="cuisines", max_length=24
            )
            normalized = cleaned.lower().strip()
            if flagged or normalized not in ALLOWED_CUISINES:
                raise ValueError("cuisine not in allowlist")
            out.append(normalized)
        return out

    @field_validator("dislikes")
    @classmethod
    def _validate_dislikes(cls, value: list[str]) -> list[str]:
        return _validate_bounded_list(
            value,
            max_items=8,
            max_len=30,
            pattern=_DISLIKE_RE,
            field_name="dislikes",
        )

    @field_validator("usual_pairings")
    @classmethod
    def _validate_usual_pairings(cls, value: list[str]) -> list[str]:
        return _validate_bounded_list(
            value,
            max_items=5,
            max_len=40,
            pattern=_PAIRING_RE,
            field_name="usual_pairings",
        )


def parse_post_order_memory(raw: str | dict[str, Any]) -> StructuredMemory:
    """Parse and validate LLM post-order memory JSON into StructuredMemory.

    Rejects any raw free-text summary or unknown fields.
    """
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("Post-order memory must be valid JSON") from exc
    elif isinstance(raw, dict):
        data = raw
    else:
        raise TypeError("Post-order memory must be a JSON object")

    if not isinstance(data, dict):
        raise TypeError("Post-order memory must be a JSON object")

    return StructuredMemory.model_validate(data)


def format_memory_for_prompt(memory: StructuredMemory) -> str:
    """Render validated structured memory fields for the prompt (no raw text)."""
    parts: list[str] = []
    if memory.cuisines:
        parts.append(f"cuisines={', '.join(memory.cuisines)}")
    if memory.spice_level:
        parts.append(f"spice_level={memory.spice_level}")
    if memory.diet:
        parts.append(f"diet={memory.diet}")
    if memory.budget_band:
        parts.append(f"budget_band={memory.budget_band}")
    if memory.dislikes:
        parts.append(f"dislikes={', '.join(memory.dislikes)}")
    if memory.usual_pairings:
        parts.append(f"usual_pairings={', '.join(memory.usual_pairings)}")
    if not parts:
        return ""
    return wrap_untrusted_text("; ".join(parts), field="memory", max_length=400)
