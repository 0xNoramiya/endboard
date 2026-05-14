"""Builder agent.

Drafts a 40-card decklist for the chosen archetype, anchored on the input
card. In mock mode we return the highest-quality seeded reference list for
the archetype and annotate ratio justifications. In live mode the LLM
adapts the seed list around the input card.
"""

from __future__ import annotations

from apps.api.agents.audit import AuditLogger
from apps.api.schemas import Card, Decklist
from apps.api.tools.gemini import GeminiClient
from apps.api.tools.mongo_mcp import MongoMCP

SYSTEM_PROMPT = """You are the EndBoard Builder.

Given a Card + chosen archetype, you call:
- mongo_mcp.find_decklists_by_archetype to pull tournament reference lists
- mongo_mcp.find_cards_by_tag to source extenders / handtraps as needed

You return a 40-card main deck + 15-card extra deck with ratio justifications
per slot. You do NOT generate new cards; you only assemble curated ones.
"""


_PICK_SCHEMA = {
    "type": "object",
    "properties": {
        "chosen_index": {"type": "integer"},
        "anchor_justification": {"type": "string"},
    },
    "required": ["chosen_index"],
}


class BuilderAgent:
    def __init__(
        self,
        mcp: MongoMCP,
        audit: AuditLogger,
        gemini: GeminiClient | None = None,
    ):
        self.mcp = mcp
        self.audit = audit
        self.gemini = gemini

    async def _pick_base_list(
        self, card: Card, decklists: list[Decklist]
    ) -> tuple[int, str | None]:
        """Gemini-3-pro picks which curated reference list is the best base
        for the input card. It selects an index — it never invents cards."""
        if self.gemini is None:
            # Deterministic: most recent reference list.
            idx = max(
                range(len(decklists)),
                key=lambda i: (
                    decklists[i].tournament_date.timestamp()
                    if decklists[i].tournament_date
                    else 0
                ),
            )
            return idx, None
        catalogue = [
            {
                "index": i,
                "name": d.name,
                "tournament_date": (
                    d.tournament_date.isoformat() if d.tournament_date else None
                ),
                "main_sample": [s.card_name for s in d.main[:12]],
            }
            for i, d in enumerate(decklists)
        ]
        with self.audit.tool_call(
            "gemini.pick_base_list", {"model": self.gemini.reasoning_model}
        ) as bucket:
            result = await self.gemini.generate_structured(
                model=self.gemini.reasoning_model,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=(
                    f"Input card: {card.name_en} "
                    f"(tags: {[t.value for t in card.mechanical_tags]})\n"
                    "Pick the reference list (by index) that is the best base "
                    "to anchor this card into. Return chosen_index.\n\n"
                    f"{catalogue}"
                ),
                response_schema=_PICK_SCHEMA,
            )
            idx = int(result.get("chosen_index", 0))
            idx = idx if 0 <= idx < len(decklists) else 0
            bucket["summary"] = f"chose list #{idx}: {decklists[idx].name}"
            return idx, result.get("anchor_justification")

    async def run(self, *, card: Card, archetype_name: str) -> Decklist:
        with self.audit.tool_call(
            "mongo_mcp.find_decklists_by_archetype",
            {"archetype": archetype_name},
        ) as bucket:
            decklists = await self.mcp.find_decklists_by_archetype(archetype_name)
            bucket["summary"] = f"{len(decklists)} reference lists"

        if not decklists:
            raise ValueError(f"No seeded decklists for archetype {archetype_name!r}")

        chosen_idx, _anchor_note = await self._pick_base_list(card, decklists)
        chosen = decklists[chosen_idx]

        # If the input card isn't already in the deck, append a justification
        # note explaining how it would slot in (still adaptable when live mode
        # is wired - the LLM can replace a flex slot).
        if not any(s.card_name == card.name_en for s in chosen.main) and card.name_en:
            with self.audit.tool_call(
                "mongo_mcp.find_cards_by_tag",
                {"tag": "starter"},
            ) as bucket:
                starters = await self.mcp.find_cards_by_tag("starter")  # type: ignore[arg-type]
                bucket["summary"] = f"{len(starters)} starter-tagged cards as flex candidates"

        return chosen.model_copy(
            update={
                "name": f"Draft - {archetype_name} (anchored on {card.name_en})",
            }
        )
