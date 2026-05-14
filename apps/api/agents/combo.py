"""Combo agent.

Retrieves a curated combo pattern matching the chosen decklist, validates it
via the deterministic rule validator, and surfaces failure transparently if
validation can't be cleared. Patterns are never generated from scratch.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.api.agents.audit import AuditLogger
from apps.api.schemas import ComboPattern, Decklist
from apps.api.tools.gemini import GeminiClient
from apps.api.tools.mongo_mcp import MongoMCP
from apps.api.validators.rules import ValidationResult, validate_combo

SYSTEM_PROMPT = """You are the EndBoard Combo agent.

Given a Decklist, you call:
- mongo_mcp.find_combo_patterns_by_archetype to retrieve candidate patterns
- rules.validate_combo on each retrieved pattern

You return the first pattern that validates. If none validate, return the
best candidate plus the failure list - never hallucinate combo steps.
"""


_ORDER_SCHEMA = {
    "type": "object",
    "properties": {
        "ordered_signatures": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
    },
    "required": ["ordered_signatures"],
}


@dataclass
class ComboResult:
    pattern: ComboPattern
    validation: ValidationResult


class ComboAgent:
    def __init__(
        self,
        mcp: MongoMCP,
        audit: AuditLogger,
        gemini: GeminiClient | None = None,
    ):
        self.mcp = mcp
        self.audit = audit
        self.gemini = gemini

    async def _prioritize(
        self, decklist: Decklist, candidates: list[ComboPattern]
    ) -> list[ComboPattern]:
        """Gemini-3-pro orders the curated candidates by which is the best
        canonical line for this decklist. It reorders signatures only — it
        never authors combo steps. Validation still gates every pattern."""
        if self.gemini is None or len(candidates) < 2:
            return candidates
        catalogue = [
            {
                "signature": c.signature,
                "starter": c.starter_card_name,
                "special_summons": c.special_summon_count,
                "handtraps_disrupted_by": [h.value for h in c.hand_traps_disrupted_by],
                "steps": len(c.steps),
            }
            for c in candidates
        ]
        with self.audit.tool_call(
            "gemini.prioritize_combos", {"model": self.gemini.reasoning_model}
        ) as bucket:
            result = await self.gemini.generate_structured(
                model=self.gemini.reasoning_model,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=(
                    f"Decklist archetype: {decklist.archetype}\n"
                    "Order these curated combo patterns from best canonical "
                    "line to worst. Return ordered_signatures (existing "
                    "signatures only).\n\n"
                    f"{catalogue}"
                ),
                response_schema=_ORDER_SCHEMA,
            )
            by_sig = {c.signature: c for c in candidates}
            ordered = [
                by_sig[s]
                for s in result.get("ordered_signatures", [])
                if s in by_sig
            ]
            # Append any candidate Gemini omitted so nothing is lost.
            for c in candidates:
                if c not in ordered:
                    ordered.append(c)
            bucket["summary"] = f"order: {[c.signature for c in ordered]}"
        return ordered

    async def run(self, decklist: Decklist) -> ComboResult:
        with self.audit.tool_call(
            "mongo_mcp.find_combo_patterns_by_archetype",
            {"archetype": decklist.archetype},
        ) as bucket:
            candidates = await self.mcp.find_combo_patterns_by_archetype(
                decklist.archetype
            )
            bucket["summary"] = (
                f"{len(candidates)} candidate patterns: "
                f"{[c.signature for c in candidates]}"
            )

        if not candidates:
            raise ValueError(
                f"No curated combo patterns for archetype {decklist.archetype!r}"
            )

        candidates = await self._prioritize(decklist, candidates)

        cards = await self.mcp.cards_index()
        first_failure: ValidationResult | None = None
        for pattern in candidates:
            with self.audit.tool_call(
                "rules.validate_combo", {"signature": pattern.signature}
            ) as bucket:
                result = validate_combo(pattern, cards)
                bucket["summary"] = (
                    "valid" if result.ok else f"{len(result.failures)} failures"
                )
            if result.ok:
                return ComboResult(pattern=pattern, validation=result)
            first_failure = first_failure or result

        # No pattern validated. Return the first candidate with its failure
        # surface so the report can be transparent.
        assert first_failure is not None
        return ComboResult(pattern=candidates[0], validation=first_failure)
