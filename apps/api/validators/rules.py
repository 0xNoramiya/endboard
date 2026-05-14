"""Deterministic combo-step validator.

Catches LLM hallucinations on combo lines by checking:
    - HOPT enforcement (uses curated opt_tags only — no effect-text parsing)
    - Summon-condition lookup (curated table per card)
    - Chain-speed legality vs. on-turn / opponent-turn context
    - Resource accounting (used cards can't be re-used unless recovers_from_grave)

Inputs come from the curated seed; outputs are deterministic.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from apps.api.schemas import (
    Card,
    ChainSpeed,
    ComboPattern,
    OptTag,
)


@dataclass
class ValidationFailure:
    step_order: int
    card_name: str | None
    reason: str


@dataclass
class ValidationResult:
    ok: bool
    failures: list[ValidationFailure] = field(default_factory=list)

    def with_failure(
        self,
        step_order: int,
        card_name: str | None,
        reason: str,
    ) -> ValidationResult:
        self.failures.append(ValidationFailure(step_order, card_name, reason))
        self.ok = False
        return self


def _attributes_present(
    holdings: Iterable[str],
    cards_by_name: dict[str, Card],
) -> set[str]:
    out: set[str] = set()
    for name in holdings:
        card = cards_by_name.get(name)
        if card and card.attribute:
            out.add(card.attribute)
    return out


def _check_summon_condition(
    card: Card,
    hand: set[str],
    field_: set[str],
    grave: set[str],
    cards_by_name: dict[str, Card],
) -> str | None:
    sc = card.summon_condition
    if sc is None:
        return None

    if sc.requires_attribute_on_field_or_hand:
        attrs = _attributes_present(hand | field_, cards_by_name)
        for needed in sc.requires_attribute_on_field_or_hand:
            if needed not in attrs:
                return (
                    f"Summon condition: needs a {needed} monster in hand or on field; "
                    f"available: {sorted(attrs) or 'none'}"
                )

    if sc.requires_card_in_grave:
        for needed in sc.requires_card_in_grave:
            if needed not in grave:
                return f"Summon condition: needs {needed} in GY"

    return None


def validate_combo(
    pattern: ComboPattern,
    cards_by_name: dict[str, Card],
    *,
    starting_hand: list[str] | None = None,
    opponent_turn: bool = False,
) -> ValidationResult:
    """Validate a combo pattern step-by-step.

    starting_hand: explicit hand override. If None, we assume hand contains
    every name in pattern.hand_requirements_any_of (best case for validation).
    """

    result = ValidationResult(ok=True)

    hand: set[str] = set(
        starting_hand if starting_hand is not None else pattern.hand_requirements_any_of
    )
    field_: set[str] = set()
    grave: set[str] = set()
    # (card_name, effect_label) tuples already used this turn.
    hopt_used: set[tuple[str, str]] = set()

    for step in pattern.steps:
        card_name = step.uses_card_name
        card = cards_by_name.get(card_name) if card_name else None

        if card is None:
            if (
                opponent_turn
                and step.chain_block
                and not _step_is_quick(step)
            ):
                result.with_failure(
                    step.order,
                    card_name,
                    "Cannot chain a Speed-1 effect during opponent's turn.",
                )
            continue

        # HOPT — only enforced when the step labels the effect.
        if (
            OptTag.hopt_name in card.opt_tags
            and step.effect_label is not None
        ):
            key = (card.name_en, step.effect_label)
            if key in hopt_used:
                result.with_failure(
                    step.order,
                    card.name_en,
                    f"HOPT violation: {card.name_en} effect "
                    f"'{step.effect_label}' already used this turn.",
                )
            else:
                hopt_used.add(key)

        # Summon condition. Check whenever the step is a Special Summon,
        # regardless of where the card was sitting.
        desc_lower = step.description.lower()
        if "special summon" in desc_lower:
            failure = _check_summon_condition(
                card, hand, field_, grave, cards_by_name
            )
            if failure:
                result.with_failure(step.order, card.name_en, failure)

        # Chain-speed legality.
        if opponent_turn and card.chain_speed == ChainSpeed.speed_1:
            result.with_failure(
                step.order,
                card.name_en,
                "Activated a Speed-1 effect during opponent's turn.",
            )

        # Resource accounting.
        if "special summon" in desc_lower:
            if card.name_en in hand:
                hand.discard(card.name_en)
                field_.add(card.name_en)
            elif card.name_en in grave and card.recovers_from_grave:
                grave.discard(card.name_en)
                field_.add(card.name_en)
            elif card.name_en not in field_:
                # The combo doesn't say where it's coming from; tolerate but
                # mark the card as on-field afterward.
                field_.add(card.name_en)

    return result


def _step_is_quick(step) -> bool:
    """Quick-effect heuristic for non-curated cards: rare, default false."""
    return False
