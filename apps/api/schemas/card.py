"""Card schema. Matches the `cards` collection in MongoDB."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from apps.api.schemas.tags import ChainSpeed, MechanicalTag, OcgStatus, OptTag

CardType = Literal[
    "monster",
    "spell",
    "trap",
]


class SummonCondition(BaseModel):
    """Hand-encoded special-summon condition for curated cards.

    Example: Snake-Eye Ash requires a FIRE monster in hand or on field to discard.
    The Rule Validator checks simulated game state against this.
    """

    requires_attribute_on_field_or_hand: list[str] = Field(default_factory=list)
    requires_type_on_field: list[str] = Field(default_factory=list)
    requires_card_in_grave: list[str] = Field(default_factory=list)
    requires_level_range: tuple[int, int] | None = None
    notes: str | None = None


class Card(BaseModel):
    konami_id: int
    name_jp: str
    name_en: str
    card_type: CardType
    attribute: str | None = None
    race: str | None = None  # YGOPRODeck's term for type (Dragon, Pyro, etc.)
    level: int | None = None
    rank: int | None = None
    link: int | None = None
    atk: int | None = None
    def_: int | None = Field(default=None, alias="def")
    scale: int | None = None
    effect_text_jp: str = ""
    effect_text_en: str = ""
    effect_embedding: list[float] | None = None
    mechanical_tags: list[MechanicalTag] = Field(default_factory=list)
    archetypes: list[str] = Field(default_factory=list)
    ocg_status: OcgStatus = OcgStatus.unlimited
    opt_tags: list[OptTag] = Field(default_factory=lambda: [OptTag.none])
    chain_speed: ChainSpeed | None = None
    summon_condition: SummonCondition | None = None
    recovers_from_grave: bool = False
    release_set: str | None = None
    last_updated: datetime = Field(default_factory=datetime.utcnow)

    model_config = {"populate_by_name": True}
