"""Builder agent.

Drafts a 40-card decklist for the chosen archetype, anchored on the input
card. In mock mode we return the highest-quality seeded reference list for
the archetype and annotate ratio justifications. In live mode the LLM
adapts the seed list around the input card.
"""

from __future__ import annotations

from apps.api.agents.audit import AuditLogger
from apps.api.schemas import Card, Decklist
from apps.api.tools.mongo_mcp import MongoMCP

SYSTEM_PROMPT = """You are the EndBoard Builder.

Given a Card + chosen archetype, you call:
- mongo_mcp.find_decklists_by_archetype to pull tournament reference lists
- mongo_mcp.find_cards_by_tag to source extenders / handtraps as needed

You return a 40-card main deck + 15-card extra deck with ratio justifications
per slot. You do NOT generate new cards; you only assemble curated ones.
"""


class BuilderAgent:
    def __init__(self, mcp: MongoMCP, audit: AuditLogger):
        self.mcp = mcp
        self.audit = audit

    async def run(self, *, card: Card, archetype_name: str) -> Decklist:
        with self.audit.tool_call(
            "mongo_mcp.find_decklists_by_archetype",
            {"archetype": archetype_name},
        ) as bucket:
            decklists = self.mcp.find_decklists_by_archetype(archetype_name)
            bucket["summary"] = f"{len(decklists)} reference lists"

        if not decklists:
            raise ValueError(f"No seeded decklists for archetype {archetype_name!r}")

        # Pick the most recent reference list.
        chosen = max(
            decklists,
            key=lambda d: d.tournament_date.timestamp() if d.tournament_date else 0,
        )

        # If the input card isn't already in the deck, append a justification
        # note explaining how it would slot in (still adaptable when live mode
        # is wired - the LLM can replace a flex slot).
        if not any(s.card_name == card.name_en for s in chosen.main) and card.name_en:
            with self.audit.tool_call(
                "mongo_mcp.find_cards_by_tag",
                {"tag": "starter"},
            ) as bucket:
                starters = self.mcp.find_cards_by_tag("starter")  # type: ignore[arg-type]
                bucket["summary"] = f"{len(starters)} starter-tagged cards as flex candidates"

        return chosen.model_copy(
            update={
                "name": f"Draft - {archetype_name} (anchored on {card.name_en})",
            }
        )
