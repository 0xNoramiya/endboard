"""Thin wrapper around MongoDB MCP server tools.

Two modes:
    - "mock"  (default) reads from data/seed/ via seed_loader. Used by the
      hackathon demo so the system runs without a live Atlas connection.
    - "live"  talks to the MongoDB MCP server at MCP_MONGO_URL over SSE,
      invoking its generic MongoDB tools (find / aggregate / update).

Every agent receives an instance of `MongoMCP`. Agents are forbidden from
importing pymongo directly. Ingestion scripts (data/ingest_scripts/) are
allowed pymongo because they are not agents.

All methods are async so the call surface is identical across modes; the
mock branch simply returns without awaiting I/O.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime
from typing import Any, Literal

from apps.api.config import get_settings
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

# MongoDB MCP server tool names. TODO: confirm against the official
# mongodb-mcp-server tool manifest once the server image is pinned (step 2).
_TOOL_FIND = "find"
_TOOL_AGGREGATE = "aggregate"
_TOOL_UPDATE_ONE = "update-one"


class MongoMCP:
    """All MongoDB access for agents flows through this class."""

    def __init__(self, mode: Mode | None = None):
        self.mode: Mode = mode or os.getenv("ENDBOARD_MODE", "mock")  # type: ignore[assignment]
        if self.mode not in ("mock", "live"):
            raise ValueError(f"invalid ENDBOARD_MODE: {self.mode}")
        settings = get_settings()
        self._db = settings.mongodb_db
        self._mcp_url = settings.mcp_mongo_url

    # ------------------------------------------------------------------
    # Live-mode MCP transport
    # ------------------------------------------------------------------

    async def _call(self, tool: str, args: dict[str, Any]) -> Any:
        """Invoke a single MCP tool over a fresh SSE session.

        A connection per call is wasteful but correct; connection pooling is
        a post-MVP optimization (TODO).
        """
        from mcp import ClientSession
        from mcp.client.sse import sse_client

        async with (
            sse_client(self._mcp_url) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            result = await session.call_tool(tool, args)
            return _parse_tool_result(result)

    async def _find(
        self,
        collection: str,
        filter_: dict[str, Any] | None = None,
        *,
        limit: int | None = None,
        sort: dict[str, int] | None = None,
    ) -> list[dict[str, Any]]:
        args: dict[str, Any] = {
            "database": self._db,
            "collection": collection,
            "filter": filter_ or {},
        }
        if limit is not None:
            args["limit"] = limit
        if sort is not None:
            args["sort"] = sort
        rows = await self._call(_TOOL_FIND, args)
        return rows if isinstance(rows, list) else []

    async def _aggregate(
        self,
        collection: str,
        pipeline: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        rows = await self._call(
            _TOOL_AGGREGATE,
            {
                "database": self._db,
                "collection": collection,
                "pipeline": pipeline,
            },
        )
        return rows if isinstance(rows, list) else []

    # ------------------------------------------------------------------
    # Card collection
    # ------------------------------------------------------------------

    async def find_card_by_name(self, name: str) -> Card | None:
        if self.mode == "mock":
            lowered = name.lower()
            for c in load_cards():
                if lowered == c.name_en.lower() or lowered in c.name_en.lower():
                    return c
            return None
        rows = await self._find(
            "cards",
            {"name_en": {"$regex": name, "$options": "i"}},
            limit=1,
        )
        return Card.model_validate(rows[0]) if rows else None

    async def atlas_search_cards(self, query: str, limit: int = 10) -> list[Card]:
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

        pipeline = [
            {
                "$search": {
                    "index": "card_text_search_index",
                    "text": {
                        "query": query,
                        "path": ["name_en", "name_jp", "effect_text_en"],
                    },
                }
            },
            {"$limit": limit},
        ]
        rows = await self._aggregate("cards", pipeline)
        return [Card.model_validate(r) for r in rows]

    async def vector_search_cards(
        self,
        seed_card: Card,
        limit: int = 10,
    ) -> list[tuple[Card, float]]:
        """Find structurally-similar cards.

        Mock mode approximates with mechanical-tag + archetype overlap.
        Live mode runs $vectorSearch against cards.effect_embedding.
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

        if not seed_card.effect_embedding:
            return []
        pipeline = [
            {
                "$vectorSearch": {
                    "index": "card_effect_vector_index",
                    "path": "effect_embedding",
                    "queryVector": seed_card.effect_embedding,
                    "numCandidates": max(limit * 10, 100),
                    "limit": limit + 1,
                }
            },
            {"$addFields": {"_score": {"$meta": "vectorSearchScore"}}},
        ]
        rows = await self._aggregate("cards", pipeline)
        out: list[tuple[Card, float]] = []
        for r in rows:
            score = r.pop("_score", 0.0)
            card = Card.model_validate(r)
            if card.name_en == seed_card.name_en:
                continue
            out.append((card, float(score)))
        return out[:limit]

    async def find_cards_by_tag(
        self, tag: MechanicalTag, limit: int = 20
    ) -> list[Card]:
        if self.mode == "mock":
            return [c for c in load_cards() if tag in c.mechanical_tags][:limit]
        rows = await self._find(
            "cards", {"mechanical_tags": str(tag)}, limit=limit
        )
        return [Card.model_validate(r) for r in rows]

    # ------------------------------------------------------------------
    # Archetype + $graphLookup-style synergy
    # ------------------------------------------------------------------

    async def get_archetype(self, name: str) -> Archetype | None:
        if self.mode == "mock":
            return archetypes_by_name().get(name)
        rows = await self._find("archetypes", {"name": name}, limit=1)
        return Archetype.model_validate(rows[0]) if rows else None

    async def list_archetypes(self) -> list[Archetype]:
        if self.mode == "mock":
            return list(archetypes_by_name().values())
        rows = await self._find("archetypes", {})
        return [Archetype.model_validate(r) for r in rows]

    async def graph_lookup_archetype_synergy(
        self, archetype_name: str
    ) -> dict[str, list[str]]:
        """From an archetype, follow splashable-engine edges to the other
        archetypes that share an engine.

        Live mode uses a real $graphLookup over an engine-edge view; mock
        mode replicates the same traversal in-process.
        """
        if self.mode == "mock":
            arch = archetypes_by_name().get(archetype_name)
            if arch is None:
                return {}
            engine_to_archs: dict[str, set[str]] = defaultdict(set)
            for a in archetypes_by_name().values():
                for eng in a.splashable_engines:
                    engine_to_archs[eng].add(a.name)
            shared: dict[str, list[str]] = {}
            for eng in arch.splashable_engines:
                neighbours = sorted(engine_to_archs[eng] - {archetype_name})
                if neighbours:
                    shared[eng] = neighbours
            return shared

        # Live: unwind engines, $graphLookup across archetypes that list the
        # same engine, project engine -> connected archetype names.
        pipeline = [
            {"$match": {"name": archetype_name}},
            {"$unwind": "$splashable_engines"},
            {
                "$graphLookup": {
                    "from": "archetypes",
                    "startWith": "$splashable_engines",
                    "connectFromField": "splashable_engines",
                    "connectToField": "splashable_engines",
                    "as": "connected",
                    "maxDepth": 0,
                }
            },
            {
                "$project": {
                    "engine": "$splashable_engines",
                    "neighbours": {
                        "$filter": {
                            "input": "$connected.name",
                            "cond": {"$ne": ["$$this", archetype_name]},
                        }
                    },
                }
            },
        ]
        rows = await self._aggregate("archetypes", pipeline)
        return {
            r["engine"]: r["neighbours"]
            for r in rows
            if r.get("neighbours")
        }

    # ------------------------------------------------------------------
    # Combo patterns
    # ------------------------------------------------------------------

    async def find_combo_patterns_by_signature(
        self, signature: str
    ) -> ComboPattern | None:
        if self.mode == "mock":
            for c in load_combos():
                if c.signature == signature:
                    return c
            return None
        rows = await self._find(
            "combo_patterns", {"signature": signature}, limit=1
        )
        return ComboPattern.model_validate(rows[0]) if rows else None

    async def find_combo_patterns_by_archetype(
        self, archetype_name: str
    ) -> list[ComboPattern]:
        if self.mode == "mock":
            return combos_by_archetype().get(archetype_name, [])
        rows = await self._find("combo_patterns", {"archetype": archetype_name})
        return [ComboPattern.model_validate(r) for r in rows]

    # ------------------------------------------------------------------
    # Decklists
    # ------------------------------------------------------------------

    async def find_decklists_by_archetype(
        self, archetype_name: str
    ) -> list[Decklist]:
        if self.mode == "mock":
            return decklists_by_archetype().get(archetype_name, [])
        rows = await self._find("decklists", {"archetype": archetype_name})
        return [Decklist.model_validate(r) for r in rows]

    # ------------------------------------------------------------------
    # Meta snapshots (time-series)
    # ------------------------------------------------------------------

    async def query_meta_snapshots(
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

        filter_: dict[str, Any] = {}
        if archetype:
            filter_["archetype"] = archetype
        if since:
            filter_["snapshot_date"] = {"$gte": since.isoformat()}
        rows = await self._find(
            "meta_snapshots", filter_, sort={"snapshot_date": 1}
        )
        return [MetaSnapshot.model_validate(r) for r in rows]

    async def latest_meta_tier(self, archetype: str) -> str | None:
        snaps = await self.query_meta_snapshots(archetype=archetype)
        if not snaps:
            return None
        return snaps[-1].tier.value

    # ------------------------------------------------------------------
    # Cards (write path - used by Ingestor)
    # ------------------------------------------------------------------

    async def upsert_card(self, card: Card) -> None:
        if self.mode == "mock":
            return  # seed data is the only source in mock mode
        await self._call(
            _TOOL_UPDATE_ONE,
            {
                "database": self._db,
                "collection": "cards",
                "filter": {"konami_id": card.konami_id},
                "update": {"$set": card.model_dump(by_alias=True, mode="json")},
                "upsert": True,
            },
        )

    # ------------------------------------------------------------------
    # Full card index (used by Combo + Simulator for validation / sim)
    # ------------------------------------------------------------------

    async def cards_index(self) -> dict[str, Card]:
        if self.mode == "mock":
            return cards_by_name()
        rows = await self._find("cards", {})
        return {r["name_en"]: Card.model_validate(r) for r in rows}


def _parse_tool_result(result: Any) -> Any:
    """Normalize an MCP CallToolResult into plain Python.

    The MongoDB MCP server returns its payload as JSON text content. We parse
    the first text block; non-JSON content is returned as a raw string.
    """
    content = getattr(result, "content", None)
    if not content:
        return []
    first = content[0]
    text = getattr(first, "text", None)
    if text is None:
        return []
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text
