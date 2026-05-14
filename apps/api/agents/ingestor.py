"""Ingestor agent.

In live mode: Gemini-3-flash sees the raw card text + ygoprodeck lookup,
returns a tagged Card. OPT tags default to `none` for non-curated cards.

In mock mode (default for demo): pulls the card from the curated seed by
name and returns it as-is.
"""

from __future__ import annotations

from apps.api.agents.audit import AuditLogger
from apps.api.schemas import Card, MechanicalTag
from apps.api.tools import ygoprodeck
from apps.api.tools.embeddings import embed_text
from apps.api.tools.gemini import GeminiClient
from apps.api.tools.mongo_mcp import MongoMCP

SYSTEM_PROMPT = """You are the EndBoard Ingestor.

Given a Yu-Gi-Oh! card name or full effect text, you:
1. Resolve the card via `ygoprodeck_lookup` if not already in the database.
2. Generate an effect-text embedding via `embed_text`.
3. Apply mechanical_tags from the fixed enum (do not invent new tags).
4. Upsert the resulting Card document via `mongo_mcp.upsert_card`.

You never invent OPT/HOPT tags — opt_tags defaults to ['none'] unless this
card already appears in the hand-curated archetype seed.
"""


_TAG_SCHEMA = {
    "type": "object",
    "properties": {
        "mechanical_tags": {
            "type": "array",
            "items": {
                "type": "string",
                "enum": [t.value for t in MechanicalTag],
            },
        }
    },
    "required": ["mechanical_tags"],
}


class IngestorAgent:
    def __init__(
        self,
        mcp: MongoMCP,
        audit: AuditLogger,
        gemini: GeminiClient | None = None,
    ):
        self.mcp = mcp
        self.audit = audit
        self.gemini = gemini

    async def _tag_with_gemini(self, card: Card) -> None:
        """Assign mechanical_tags from the fixed enum via Gemini-3-flash.

        Only runs for non-curated cards (those that arrive untagged). OPT
        tags are never inferred here — they stay `none` unless curated.
        """
        if self.gemini is None or card.mechanical_tags:
            return
        with self.audit.tool_call(
            "gemini.tag_card", {"model": self.gemini.tagging_model}
        ) as bucket:
            result = await self.gemini.generate_structured(
                model=self.gemini.tagging_model,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=(
                    f"Card: {card.name_en}\n"
                    f"Type: {card.card_type}\n"
                    f"Effect: {card.effect_text_en}\n\n"
                    "Return mechanical_tags from the fixed enum only."
                ),
                response_schema=_TAG_SCHEMA,
            )
            raw = result.get("mechanical_tags", [])
            card.mechanical_tags = [
                MechanicalTag(t) for t in raw if t in MechanicalTag.__members__
                or t in [m.value for m in MechanicalTag]
            ]
            bucket["summary"] = f"tagged: {[t.value for t in card.mechanical_tags]}"

    async def run(self, *, card_name: str | None, card_text: str | None) -> Card:
        query = card_name or card_text or ""

        with self.audit.tool_call(
            "ygoprodeck_lookup", {"name": query}
        ) as bucket:
            card = ygoprodeck.lookup_card(query) if card_name else None
            if card is None:
                card = await self.mcp.find_card_by_name(query)
            bucket["summary"] = (
                f"resolved -> {card.name_en}" if card else "no match in seed"
            )

        if card is None:
            # Fallback: synthetic card from raw text so downstream can still flow.
            card = Card(
                konami_id=0,
                name_en=query[:40] or "Unknown",
                name_jp=query[:40] or "Unknown",
                card_type="monster",
                effect_text_en=card_text or "",
            )

        # Non-curated cards arrive untagged; Gemini-3-flash assigns enum tags.
        await self._tag_with_gemini(card)

        with self.audit.tool_call(
            "embed_text", {"chars": len(card.effect_text_en)}
        ) as bucket:
            if not card.effect_embedding:
                card.effect_embedding = embed_text(card.effect_text_en or card.name_en)
            bucket["summary"] = f"dims={len(card.effect_embedding)}"

        with self.audit.tool_call(
            "mongo_mcp.upsert_card", {"name": card.name_en}
        ) as bucket:
            await self.mcp.upsert_card(card)
            bucket["summary"] = f"upserted {card.name_en}"

        return card
