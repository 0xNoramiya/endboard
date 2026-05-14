"""Pydantic schemas matching MongoDB document shapes."""

from apps.api.schemas.archetype import (
    Archetype,
    ComboPattern,
    ComboStep,
    EndBoardPiece,
)
from apps.api.schemas.card import Card, SummonCondition
from apps.api.schemas.decklist import Decklist, DeckSlot, HandEfficiency
from apps.api.schemas.meta import MetaSnapshot
from apps.api.schemas.mission import Mission, PlannedStep, ToolCall
from apps.api.schemas.tags import (
    ChainSpeed,
    Handtrap,
    MechanicalTag,
    OcgStatus,
    OptTag,
    Tier,
)

__all__ = [
    "Archetype",
    "Card",
    "ChainSpeed",
    "ComboPattern",
    "ComboStep",
    "DeckSlot",
    "Decklist",
    "EndBoardPiece",
    "HandEfficiency",
    "Handtrap",
    "MechanicalTag",
    "MetaSnapshot",
    "Mission",
    "OcgStatus",
    "OptTag",
    "PlannedStep",
    "SummonCondition",
    "Tier",
    "ToolCall",
]
