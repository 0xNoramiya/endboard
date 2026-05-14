"""Matcher agent.

Ranks current-meta OCG archetypes by structural fit with the input card.
Uses hybrid retrieval (vector + Atlas Search) + $graphLookup-style synergy
walking + meta-snapshot weighting so matches favour archetypes that are
actually performing.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.api.agents.audit import AuditLogger
from apps.api.schemas import Card, Tier
from apps.api.tools.mongo_mcp import MongoMCP

SYSTEM_PROMPT = """You are the EndBoard Matcher.

Given a tagged Card, you call:
- mongo_mcp.vector_search_cards   for structurally-similar cards
- mongo_mcp.atlas_search_cards    for name / effect-text matches
- mongo_mcp.graph_lookup_archetype_synergy for engine-overlap edges
- mongo_mcp.query_meta_snapshots  so matches favor currently-performing archetypes

You rank archetypes by (overlap_score * meta_weight) and return the top 3.
"""

TIER_WEIGHT = {Tier.tier_1: 1.0, Tier.tier_2: 0.7, Tier.rogue: 0.4}


@dataclass
class ArchetypeMatch:
    name: str
    score: float
    rationale: list[str]


class MatcherAgent:
    def __init__(self, mcp: MongoMCP, audit: AuditLogger):
        self.mcp = mcp
        self.audit = audit

    async def run(self, card: Card) -> list[ArchetypeMatch]:
        # 1. Vector search for similar cards.
        with self.audit.tool_call(
            "mongo_mcp.vector_search_cards", {"seed": card.name_en, "limit": 10}
        ) as bucket:
            similar = self.mcp.vector_search_cards(card, limit=10)
            bucket["summary"] = f"{len(similar)} structurally-similar cards"

        # 2. Atlas Search by name/effect.
        with self.audit.tool_call(
            "mongo_mcp.atlas_search_cards", {"q": card.name_en[:40], "limit": 5}
        ) as bucket:
            text_hits = self.mcp.atlas_search_cards(card.name_en, limit=5)
            bucket["summary"] = f"{len(text_hits)} text matches"

        # 3. Build a candidate-archetype histogram weighted by score.
        scores: dict[str, float] = {}
        rationale: dict[str, list[str]] = {}

        for c, sim in similar:
            for a in c.archetypes:
                scores[a] = scores.get(a, 0.0) + sim
                rationale.setdefault(a, []).append(
                    f"shares mechanics with {c.name_en}"
                )

        for c in text_hits:
            for a in c.archetypes:
                scores[a] = scores.get(a, 0.0) + 0.5
                rationale.setdefault(a, []).append(f"name overlap with {c.name_en}")

        # The card's own archetype tags are the strongest signal. Tags on the
        # card are root archetype names (e.g. "Snake-Eye"); the seeded
        # archetypes are full build names ("Snake-Eye Fiendsmith"). Allow a
        # substring match so the tag → archetype hop lands cleanly.
        all_archetypes = [a.name for a in self.mcp.list_archetypes()]
        for tag in card.archetypes:
            tag_lower = tag.lower()
            for a_name in all_archetypes:
                if tag_lower in a_name.lower():
                    scores[a_name] = scores.get(a_name, 0.0) + 5.0
                    rationale.setdefault(a_name, []).append(
                        f"card carries the {tag!r} archetype tag"
                    )

        # 4. Graph-lookup synergy: for each candidate archetype, follow shared
        # engines to find adjacent archetypes that might fit better.
        for a in list(scores.keys()):
            with self.audit.tool_call(
                "mongo_mcp.graph_lookup_archetype_synergy", {"archetype": a}
            ) as bucket:
                synergy = self.mcp.graph_lookup_archetype_synergy(a)
                bucket["summary"] = (
                    f"{a}: shared engines {list(synergy.keys())[:3]}"
                )
            for neighbours in synergy.values():
                for n in neighbours:
                    scores[n] = scores.get(n, 0.0) + 0.3
                    rationale.setdefault(n, []).append(
                        f"shared splashable engine with {a}"
                    )

        # 5. Meta-snapshot weighting — only keep archetypes seeded in meta.
        archetypes_seen = set(scores.keys())
        for a in list(archetypes_seen):
            with self.audit.tool_call(
                "mongo_mcp.query_meta_snapshots", {"archetype": a}
            ) as bucket:
                tier = self.mcp.latest_meta_tier(a)
                bucket["summary"] = f"{a}: tier={tier or 'unknown'}"
            if tier is None:
                scores.pop(a, None)
                continue
            weight = TIER_WEIGHT.get(Tier(tier), 0.3)
            scores[a] *= weight

        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        return [
            ArchetypeMatch(name=a, score=round(s, 3), rationale=rationale.get(a, []))
            for a, s in ranked[:3]
        ]
