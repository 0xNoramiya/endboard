"""Thin wrapper around MongoDB MCP server tools.

Two modes:
    - "mock"  (default) reads from data/seed/ via seed_loader. Used by the
      hackathon demo so the system runs without a live Atlas connection.
    - "live"  talks to the MongoDB MCP server at MCP_MONGO_URL. Wired up
      step-by-step as credentials become available.

Every agent receives an instance of `MongoMCP`. Agents are forbidden from
importing pymongo directly. Ingestion scripts (data/ingest_scripts/) are
allowed pymongo because they are not agents.
"""

from __future__ import annotations

import os
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Literal

from apps.api.schemas import (
    Archetype,
    Card,
    ComboPattern,
    Decklist,
    MechanicalTag,
    MetaSnapshot,
)
from apps.api.tools.seed_loader import (
    archetypes_by_name,
    cards_by_name,
    combos_by_archetype,
    decklists_by_archetype,
    load_cards,
    load_combos,
    load_meta_snapshots,
)

Mode = Literal["mock", "live"]


class MongoMCP:
    """All MongoDB access for agents flows through this class."""

    def __init__(self, mode: Mode | None = None):
        self.mode: Mode = mode or os.getenv("ENDBOARD_MODE", "mock")  # type: ignore[assignment]
        if self.mode not in ("mock", "live"):
            raise ValueError(f"invalid ENDBOARD_MODE: {self.mode}")

    # ------------------------------------------------------------------
    # Card collection
    # ------------------------------------------------------------------

    def find_card_by_name(self, name: str) -> Card | None:
        if self.mode == "mock":
            # case-insensitive contains match
            lowered = name.lower()
            for c in load_cards():
                if lowered == c.name_en.lower() or lowered in c.name_en.lower():
                    return c
            return None
        raise NotImplementedError("live mode pending step 2 of build order")

    def atlas_search_cards(self, query: str, limit: int = 10) -> list[Card]:
        if self.mode == "mock":
            ql = query.lower()
            scored: list[tuple[int, Card]] = []
            for c in load_cards():
                score = 0
                if ql == c.name_en.lower():
                    score += 100
                if ql in c.name_en.lower():
                    score += 10
                if ql in c.effect_text_en.lower():
                    score += 1
                if score:
                    scored.append((score, c))
            scored.sort(key=lambda t: -t[0])
            return [c for _, c in scored[:limit]]
        raise NotImplementedError("live mode pending step 2 of build order")

    def vector_search_cards(
        self,
        seed_card: Card,
        limit: int = 10,
    ) -> list[tuple[Card, float]]:
        """Find structurally-similar cards.

        In mock mode we approximate the vector search with mechanical-tag
        overlap + archetype overlap. The real implementation does cosine
        similarity against `cards.effect_embedding`.
        """
        if self.mode == "mock":
            seed_tags = set(seed_card.mechanical_tags)
            seed_archs = set(seed_card.archetypes)
            scored: list[tuple[Card, float]] = []
            for c in load_cards():
                if c.name_en == seed_card.name_en:
                    continue
                tag_overlap = len(seed_tags & set(c.mechanical_tags))
                arch_overlap = len(seed_archs & set(c.archetypes))
                if tag_overlap == 0 and arch_overlap == 0:
                    continue
                score = arch_overlap * 1.5 + tag_overlap * 0.5
                scored.append((c, score))
            scored.sort(key=lambda t: -t[1])
            return scored[:limit]
        raise NotImplementedError("live mode pending step 2 of build order")

    def find_cards_by_tag(self, tag: MechanicalTag, limit: int = 20) -> list[Card]:
        if self.mode == "mock":
            return [c for c in load_cards() if tag in c.mechanical_tags][:limit]
        raise NotImplementedError("live mode pending step 2 of build order")

    # ------------------------------------------------------------------
    # Archetype + $graphLookup-style synergy
    # ------------------------------------------------------------------

    def get_archetype(self, name: str) -> Archetype | None:
        if self.mode == "mock":
            return archetypes_by_name().get(name)
        raise NotImplementedError("live mode pending step 2 of build order")

    def list_archetypes(self) -> list[Archetype]:
        if self.mode == "mock":
            return list(archetypes_by_name().values())
        raise NotImplementedError("live mode pending step 2 of build order")

    def graph_lookup_archetype_synergy(self, archetype_name: str) -> dict[str, list[str]]:
        """Approximates $graphLookup: from an archetype, follow its splashable
        engines into the other archetypes that also use them, and surface the
        common-tech / shared-card edges.
        """
        if self.mode == "mock":
            arch = archetypes_by_name().get(archetype_name)
            if arch is None:
                return {}
            # Build edge map: engine -> archetypes that include it.
            engine_to_archs: dict[str, set[str]] = defaultdict(set)
            for a in archetypes_by_name().values():
                for eng in a.splashable_engines:
                    engine_to_archs[eng].add(a.name)
            shared_engines: dict[str, list[str]] = {}
            for eng in arch.splashable_engines:
                neighbours = sorted(engine_to_archs[eng] - {archetype_name})
                if neighbours:
                    shared_engines[eng] = neighbours
            return shared_engines
        raise NotImplementedError("live mode pending step 2 of build order")

    # ------------------------------------------------------------------
    # Combo patterns
    # ------------------------------------------------------------------

    def find_combo_patterns_by_signature(self, signature: str) -> ComboPattern | None:
        if self.mode == "mock":
            for c in load_combos():
                if c.signature == signature:
                    return c
            return None
        raise NotImplementedError("live mode pending step 2 of build order")

    def find_combo_patterns_by_archetype(self, archetype_name: str) -> list[ComboPattern]:
        if self.mode == "mock":
            return combos_by_archetype().get(archetype_name, [])
        raise NotImplementedError("live mode pending step 2 of build order")

    # ------------------------------------------------------------------
    # Decklists
    # ------------------------------------------------------------------

    def find_decklists_by_archetype(self, archetype_name: str) -> list[Decklist]:
        if self.mode == "mock":
            return decklists_by_archetype().get(archetype_name, [])
        raise NotImplementedError("live mode pending step 2 of build order")

    # ------------------------------------------------------------------
    # Meta snapshots (time-series)
    # ------------------------------------------------------------------

    def query_meta_snapshots(
        self,
        *,
        archetype: str | None = None,
        since: datetime | None = None,
    ) -> list[MetaSnapshot]:
        if self.mode == "mock":
            snaps = load_meta_snapshots()
            if archetype:
                snaps = [s for s in snaps if s.archetype == archetype]
            if since:
                snaps = [s for s in snaps if s.snapshot_date >= since]
            return sorted(snaps, key=lambda s: s.snapshot_date)
        raise NotImplementedError("live mode pending step 2 of build order")

    def latest_meta_tier(self, archetype: str) -> str | None:
        snaps = self.query_meta_snapshots(archetype=archetype)
        if not snaps:
            return None
        return snaps[-1].tier.value

    # ------------------------------------------------------------------
    # Cards (write path - used by Ingestor)
    # ------------------------------------------------------------------

    def upsert_card(self, card: Card) -> None:
        if self.mode == "mock":
            # No-op in mock mode; seed data is the only source.
            return
        raise NotImplementedError("live mode pending step 2 of build order")

    # ------------------------------------------------------------------
    # All cards (for `find_card_by_name` fallback - the seeded universe)
    # ------------------------------------------------------------------

    def cards_index(self) -> dict[str, Card]:
        return cards_by_name()
