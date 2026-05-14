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
from apps.api.tools.gemini import GeminiClient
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

_RANKING_SCHEMA = {
    "type": "object",
    "properties": {
        "matches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "archetype": {"type": "string"},
                    "score": {"type": "number"},
                    "rationale": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["archetype", "score", "rationale"],
            },
        }
    },
    "required": ["matches"],
}


@dataclass
class ArchetypeMatch:
    name: str
    score: float
    rationale: list[str]


class MatcherAgent:
    def __init__(
        self,
        mcp: MongoMCP,
        audit: AuditLogger,
        gemini: GeminiClient | None = None,
    ):
        self.mcp = mcp
        self.audit = audit
        self.gemini = gemini

    async def run(self, card: Card) -> list[ArchetypeMatch]:
        # 1. Vector search for similar cards.
        with self.audit.tool_call(
            "mongo_mcp.vector_search_cards", {"seed": card.name_en, "limit": 10}
        ) as bucket:
            similar = await self.mcp.vector_search_cards(card, limit=10)
            bucket["summary"] = f"{len(similar)} structurally-similar cards"

        # 2. Atlas Search by name/effect.
        with self.audit.tool_call(
            "mongo_mcp.atlas_search_cards", {"q": card.name_en[:40], "limit": 5}
        ) as bucket:
            text_hits = await self.mcp.atlas_search_cards(card.name_en, limit=5)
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
        all_archetypes = [a.name for a in await self.mcp.list_archetypes()]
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
                synergy = await self.mcp.graph_lookup_archetype_synergy(a)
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
                tier = await self.mcp.latest_meta_tier(a)
                bucket["summary"] = f"{a}: tier={tier or 'unknown'}"
            if tier is None:
                scores.pop(a, None)
                continue
            weight = TIER_WEIGHT.get(Tier(tier), 0.3)
            scores[a] *= weight

        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        deterministic = [
            ArchetypeMatch(name=a, score=round(s, 3), rationale=rationale.get(a, []))
            for a, s in ranked[:3]
        ]

        if self.gemini is None:
            return deterministic

        # Live mode: Gemini-3-pro reasons over the retrieved evidence and
        # produces the final ranking. The candidate set is constrained to
        # what retrieval surfaced — Gemini ranks, it does not invent.
        evidence = {
            "card": {
                "name": card.name_en,
                "mechanical_tags": [t.value for t in card.mechanical_tags],
                "archetypes": card.archetypes,
                "effect": card.effect_text_en,
            },
            "candidate_archetypes": [
                {
                    "archetype": a,
                    "heuristic_score": round(s, 3),
                    "evidence": rationale.get(a, []),
                }
                for a, s in ranked
            ],
        }
        with self.audit.tool_call(
            "gemini.rank_archetypes", {"model": self.gemini.reasoning_model}
        ) as bucket:
            result = await self.gemini.generate_structured(
                model=self.gemini.reasoning_model,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=(
                    "Rank the candidate archetypes for this card by structural "
                    "fit and current-meta relevance. Only choose from the "
                    "candidate_archetypes list. Return the top 3.\n\n"
                    f"{evidence}"
                ),
                response_schema=_RANKING_SCHEMA,
            )
            valid = {a for a, _ in ranked}
            matches = [
                ArchetypeMatch(
                    name=m["archetype"],
                    score=float(m.get("score", 0.0)),
                    rationale=list(m.get("rationale", [])),
                )
                for m in result.get("matches", [])
                if m.get("archetype") in valid
            ]
            bucket["summary"] = f"ranked {[m.name for m in matches]}"
        return matches or deterministic
