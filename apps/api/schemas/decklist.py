"""Decklist + hand-efficiency schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DeckSlot(BaseModel):
    card_name: str
    count: int
    role_justification: str | None = None


class HandEfficiency(BaseModel):
    brick_rate: float
    starter_density: float
    ash_through_rate: float
    maxxc_through_rate: float
    droll_through_rate: float
    sample_size: int = 100_000


class Decklist(BaseModel):
    name: str
    archetype: str
    format: Literal["OCG"] = "OCG"
    main: list[DeckSlot]
    extra: list[DeckSlot]
    side: list[DeckSlot] = Field(default_factory=list)
    hand_efficiency: HandEfficiency | None = None
    author: str | None = None
    source_url: str | None = None
    tournament_date: datetime | None = None

    def main_total(self) -> int:
        return sum(s.count for s in self.main)

    def extra_total(self) -> int:
        return sum(s.count for s in self.extra)
