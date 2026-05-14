"""Load and validate seed JSON against Pydantic schemas.

Used by the MCP-mock tool layer when running without a live Atlas connection.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from apps.api.schemas import (
    Archetype,
    Card,
    ComboPattern,
    Decklist,
    MetaSnapshot,
)

SEED_DIR = Path(__file__).resolve().parents[3] / "data" / "seed"


def _read(name: str) -> list[dict]:
    with (SEED_DIR / name).open("r", encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache
def load_cards() -> list[Card]:
    return [Card.model_validate(c) for c in _read("cards.json")]


@lru_cache
def load_archetypes() -> list[Archetype]:
    return [Archetype.model_validate(a) for a in _read("archetypes.json")]


@lru_cache
def load_combos() -> list[ComboPattern]:
    return [ComboPattern.model_validate(c) for c in _read("combos.json")]


@lru_cache
def load_decklists() -> list[Decklist]:
    return [Decklist.model_validate(d) for d in _read("decklists.json")]


@lru_cache
def load_meta_snapshots() -> list[MetaSnapshot]:
    return [MetaSnapshot.model_validate(m) for m in _read("meta_snapshots.json")]


def cards_by_name() -> dict[str, Card]:
    return {c.name_en: c for c in load_cards()}


def archetypes_by_name() -> dict[str, Archetype]:
    return {a.name: a for a in load_archetypes()}


def combos_by_archetype() -> dict[str, list[ComboPattern]]:
    out: dict[str, list[ComboPattern]] = {}
    for c in load_combos():
        out.setdefault(c.archetype, []).append(c)
    return out


def decklists_by_archetype() -> dict[str, list[Decklist]]:
    out: dict[str, list[Decklist]] = {}
    for d in load_decklists():
        out.setdefault(d.archetype, []).append(d)
    return out
