"""Combo agent.

Retrieves a curated combo pattern matching the chosen decklist, validates it
via the deterministic rule validator, and surfaces failure transparently if
validation can't be cleared. Patterns are never generated from scratch.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.api.agents.audit import AuditLogger
from apps.api.schemas import ComboPattern, Decklist
from apps.api.tools.mongo_mcp import MongoMCP
from apps.api.validators.rules import ValidationResult, validate_combo

SYSTEM_PROMPT = """You are the EndBoard Combo agent.

Given a Decklist, you call:
- mongo_mcp.find_combo_patterns_by_archetype to retrieve candidate patterns
- rules.validate_combo on each retrieved pattern

You return the first pattern that validates. If none validate, return the
best candidate plus the failure list - never hallucinate combo steps.
"""


@dataclass
class ComboResult:
    pattern: ComboPattern
    validation: ValidationResult


class ComboAgent:
    def __init__(self, mcp: MongoMCP, audit: AuditLogger):
        self.mcp = mcp
        self.audit = audit

    async def run(self, decklist: Decklist) -> ComboResult:
        with self.audit.tool_call(
            "mongo_mcp.find_combo_patterns_by_archetype",
            {"archetype": decklist.archetype},
        ) as bucket:
            candidates = self.mcp.find_combo_patterns_by_archetype(decklist.archetype)
            bucket["summary"] = (
                f"{len(candidates)} candidate patterns: "
                f"{[c.signature for c in candidates]}"
            )

        if not candidates:
            raise ValueError(
                f"No curated combo patterns for archetype {decklist.archetype!r}"
            )

        cards = self.mcp.cards_index()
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
