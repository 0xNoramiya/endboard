"""Planner agent.

Top-level router. Classifies the user query, builds a plan, dispatches the
sub-agents in order, and assembles the final report. Every step is logged
through the shared AuditLogger so the Mission audit trail is complete.

Off-task queries are refused at the routing step.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from apps.api.agents.audit import AuditLogger
from apps.api.agents.builder import BuilderAgent
from apps.api.agents.combo import ComboAgent, ComboResult
from apps.api.agents.ingestor import IngestorAgent
from apps.api.agents.matcher import ArchetypeMatch, MatcherAgent
from apps.api.agents.simulator import SimulatorAgent
from apps.api.schemas import (
    Card,
    Decklist,
    HandEfficiency,
    Mission,
    PlannedStep,
)
from apps.api.tools.gemini import GeminiClient
from apps.api.tools.mongo_mcp import MongoMCP

SYSTEM_PROMPT = """You are the EndBoard Planner.

You classify the user query into one of:
    - card_analysis        (the hero flow)
    - board_break          (analyze how to break a given board - stretch)
    - gap_check            (analyze a decklist for missing pieces - stretch)
    - off_topic_refusal    (anything that isn't a YGO OCG-meta deckbuilding question)

For card_analysis you call, in order:
    Ingestor -> Matcher -> Builder -> Combo -> Simulator

You never produce decklists or combo lines yourself. You only orchestrate.
"""


@dataclass
class AnalyzeReport:
    card: Card
    matches: list[ArchetypeMatch]
    decklist: Decklist
    combo: ComboResult
    efficiency: HandEfficiency
    mission: Mission

    def to_dict(self) -> dict[str, Any]:
        return {
            "card": self.card.model_dump(mode="json"),
            "matches": [
                {
                    "archetype": m.name,
                    "score": m.score,
                    "rationale": m.rationale,
                }
                for m in self.matches
            ],
            "decklist": self.decklist.model_dump(mode="json"),
            "combo": {
                "pattern": self.combo.pattern.model_dump(mode="json"),
                "validation": {
                    "ok": self.combo.validation.ok,
                    "failures": [
                        {
                            "step": f.step_order,
                            "card": f.card_name,
                            "reason": f.reason,
                        }
                        for f in self.combo.validation.failures
                    ],
                },
            },
            "efficiency": self.efficiency.model_dump(mode="json"),
            "mission_id": self.mission.mission_id,
        }


_INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "enum": [
                "card_analysis",
                "board_break",
                "gap_check",
                "off_topic_refusal",
            ],
        },
        "reason": {"type": "string"},
    },
    "required": ["intent"],
}


def _classify_intent_heuristic(
    card_name: str | None, card_text: str | None
) -> str:
    if not card_name and not card_text:
        return "off_topic_refusal"
    haystack = f"{card_name or ''} {card_text or ''}".lower()
    off_topic_markers = (
        "weather",
        "stock",
        "recipe",
        "essay",
        "joke",
        "translate this",
    )
    if any(m in haystack for m in off_topic_markers):
        return "off_topic_refusal"
    return "card_analysis"


class PlannerAgent:
    def __init__(
        self,
        mcp: MongoMCP,
        audit: AuditLogger,
        gemini: GeminiClient | None = None,
    ):
        self.mcp = mcp
        self.audit = audit
        # Auto-wire Gemini in live mode; mock mode leaves it None.
        self.gemini = gemini if gemini is not None else GeminiClient.from_env()
        self.ingestor = IngestorAgent(mcp, audit, self.gemini)
        self.matcher = MatcherAgent(mcp, audit, self.gemini)
        self.builder = BuilderAgent(mcp, audit, self.gemini)
        self.combo = ComboAgent(mcp, audit, self.gemini)
        self.simulator = SimulatorAgent(mcp, audit)

    async def _classify_intent(
        self, card_name: str | None, card_text: str | None
    ) -> str:
        if self.gemini is None:
            return _classify_intent_heuristic(card_name, card_text)
        with self.audit.tool_call(
            "gemini.classify_intent", {"model": self.gemini.reasoning_model}
        ) as bucket:
            result = await self.gemini.generate_structured(
                model=self.gemini.reasoning_model,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=(
                    "Classify this request.\n"
                    f"card_name: {card_name!r}\n"
                    f"card_text: {card_text!r}"
                ),
                response_schema=_INTENT_SCHEMA,
            )
            intent = result.get("intent", "card_analysis")
            bucket["summary"] = f"intent={intent}"
        return intent

    async def analyze(
        self,
        *,
        card_name: str | None = None,
        card_text: str | None = None,
    ) -> AnalyzeReport | Mission:
        self.audit.user_query = {
            "card_name": card_name,
            "card_text": card_text,
        }
        intent = await self._classify_intent(card_name, card_text)

        if intent == "off_topic_refusal":
            self.audit.set_plan([])
            mission = self.audit.finalize(
                intent,
                {
                    "refusal": (
                        "EndBoard only answers OCG-meta Yu-Gi-Oh! deckbuilding "
                        "questions. Try pasting a card name or effect text."
                    )
                },
            )
            return mission

        plan = [
            PlannedStep(order=1, agent="Ingestor", intent="resolve and tag card"),
            PlannedStep(order=2, agent="Matcher", intent="rank archetypes"),
            PlannedStep(order=3, agent="Builder", intent="draft 40-card list"),
            PlannedStep(order=4, agent="Combo", intent="retrieve canonical combo line"),
            PlannedStep(order=5, agent="Simulator", intent="100k Monte Carlo"),
        ]
        self.audit.set_plan(plan)

        card = await self.ingestor.run(card_name=card_name, card_text=card_text)
        self.audit.emit("agent_complete", {"agent": "Ingestor", "card": card.name_en})

        matches = await self.matcher.run(card)
        self.audit.emit(
            "agent_complete",
            {"agent": "Matcher", "top": [m.name for m in matches]},
        )

        chosen_archetype = matches[0].name if matches else card.archetypes[0]
        decklist = await self.builder.run(card=card, archetype_name=chosen_archetype)
        self.audit.emit(
            "agent_complete",
            {"agent": "Builder", "archetype": chosen_archetype},
        )

        combo_result = await self.combo.run(decklist)
        self.audit.emit(
            "agent_complete",
            {
                "agent": "Combo",
                "signature": combo_result.pattern.signature,
                "valid": combo_result.validation.ok,
            },
        )

        efficiency = await self.simulator.run(
            decklist=decklist,
            patterns=[combo_result.pattern],
        )
        # Stamp efficiency back onto the decklist before finalizing.
        decklist = decklist.model_copy(update={"hand_efficiency": efficiency})
        self.audit.emit(
            "agent_complete",
            {
                "agent": "Simulator",
                "brick_rate": efficiency.brick_rate,
            },
        )

        report = AnalyzeReport(
            card=card,
            matches=matches,
            decklist=decklist,
            combo=combo_result,
            efficiency=efficiency,
            mission=self.audit.finalize("card_analysis", None),
        )
        # Replace the placeholder finalize with the real final_result.
        report.mission.final_result = report.to_dict()
        return report
