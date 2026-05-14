"""Archetype + ComboPattern schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from apps.api.schemas.tags import Handtrap, MechanicalTag, Tier


class ComboStep(BaseModel):
    order: int
    description: str
    requires_card_role: MechanicalTag | None = None
    uses_card_name: str | None = None
    chain_block: bool = True
    notes: str | None = None
    # effect_label disambiguates between multiple HOPT effects on the same card.
    # Two steps that share (uses_card_name, effect_label) are an HOPT violation
    # if the card carries `hopt_name` in opt_tags. Steps with effect_label=None
    # are NOT subject to HOPT tracking (the validator can't tell if it is the
    # same effect or a separate one without the label).
    effect_label: str | None = None


class EndBoardPiece(BaseModel):
    card_name: str
    location: Literal["main_monster_zone", "extra_monster_zone", "spell_trap_zone"]
    negates: list[str] = Field(default_factory=list)


class ComboPattern(BaseModel):
    signature: str  # e.g., "snake-eye-baseline-1card"
    archetype: str
    required_roles: list[MechanicalTag]
    starter_card_name: str  # the single card that unlocks the combo (if 1-card)
    steps: list[ComboStep]
    resulting_board: list[EndBoardPiece]
    hand_traps_disrupted_by: list[Handtrap] = Field(default_factory=list)
    resource_cost: dict[str, int] = Field(default_factory=dict)
    source_deck: str | None = None
    source_url: str | None = None

    # Fields consumed by the Monte Carlo simulator. Hand-curated per pattern.
    hand_requirements_any_of: list[str] = Field(default_factory=list)
    hand_requirements_count: int = 1
    special_summon_count: int = 0
    requires_search_after_starter: bool = True


class Archetype(BaseModel):
    name: str
    core_cards: list[str]
    splashable_engines: list[str] = Field(default_factory=list)
    typical_end_board: list[str] = Field(default_factory=list)
    combo_pattern_signatures: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    common_techs: list[str] = Field(default_factory=list)
    ocg_tier: Tier = Tier.rogue
    last_meta_update: datetime = Field(default_factory=datetime.utcnow)
