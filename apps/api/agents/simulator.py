"""Simulator agent (deterministic - no LLM).

Wraps monte_carlo.run and writes the resulting HandEfficiency onto the
decklist's hand_efficiency field. The agent class exists for symmetry with
the others and so every step shows up in the mission audit trail.
"""

from __future__ import annotations

from apps.api.agents.audit import AuditLogger
from apps.api.schemas import ComboPattern, Decklist, HandEfficiency
from apps.api.sim.monte_carlo import run as monte_carlo_run
from apps.api.tools.mongo_mcp import MongoMCP


class SimulatorAgent:
    def __init__(self, mcp: MongoMCP, audit: AuditLogger):
        self.mcp = mcp
        self.audit = audit

    async def run(
        self,
        *,
        decklist: Decklist,
        patterns: list[ComboPattern],
        hands: int = 100_000,
    ) -> HandEfficiency:
        cards = await self.mcp.cards_index()
        with self.audit.tool_call(
            "monte_carlo.run",
            {"hands": hands, "archetype": decklist.archetype},
        ) as bucket:
            res = monte_carlo_run(decklist, patterns, cards, hands=hands, seed=42)
            bucket["summary"] = (
                f"brick={res.efficiency.brick_rate:.1%} "
                f"starters/hand={res.efficiency.starter_density:.2f} "
                f"ash={res.efficiency.ash_through_rate:.1%} "
                f"maxxC={res.efficiency.maxxc_through_rate:.1%} "
                f"droll={res.efficiency.droll_through_rate:.1%} "
                f"({res.duration_ms}ms)"
            )
        return res.efficiency
