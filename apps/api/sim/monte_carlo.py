"""Pure-Python / numpy Monte Carlo simulator.

Given a decklist + curated combo patterns for its archetype, samples opening
hands and computes:
    - brick_rate           % hands with 0 starters AND 0 extenders
    - starter_density      mean starters per hand
    - ash_through_rate     % hands that still reach an end board after
                           the first searcher / engine_core is removed
    - maxxc_through_rate   % hands that reach an end board using only
                           patterns that perform ≤ 2 special summons
    - droll_through_rate   % hands that reach an end board after the first
                           searcher is removed AND only patterns marked
                           safe-under-Droll (no further searches) are allowed

No LLM is invoked. Numbers are computed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from apps.api.schemas import (
    Card,
    ComboPattern,
    Decklist,
    HandEfficiency,
    MechanicalTag,
)


@dataclass(frozen=True)
class SimResult:
    efficiency: HandEfficiency
    duration_ms: int


def _expand_deck(decklist: Decklist) -> list[str]:
    deck: list[str] = []
    for slot in decklist.main:
        deck.extend([slot.card_name] * slot.count)
    return deck


def _build_tag_matrix(
    deck_card_names: list[str],
    cards_by_name: dict[str, Card],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return per-deck-slot boolean arrays for the tags we care about."""
    n = len(deck_card_names)
    is_starter = np.zeros(n, dtype=bool)
    is_extender = np.zeros(n, dtype=bool)
    is_handtrap = np.zeros(n, dtype=bool)
    is_searcher = np.zeros(n, dtype=bool)
    is_engine_core = np.zeros(n, dtype=bool)

    for i, name in enumerate(deck_card_names):
        card = cards_by_name.get(name)
        if card is None:
            continue
        tags = set(card.mechanical_tags)
        if MechanicalTag.starter in tags:
            is_starter[i] = True
        if MechanicalTag.extender in tags:
            is_extender[i] = True
        if MechanicalTag.handtrap in tags:
            is_handtrap[i] = True
        if MechanicalTag.searcher in tags:
            is_searcher[i] = True
        if MechanicalTag.engine_core in tags:
            is_engine_core[i] = True

    return is_starter, is_extender, is_handtrap, is_searcher, is_engine_core


def _can_execute(
    hand_names: list[str],
    pattern: ComboPattern,
) -> bool:
    if not pattern.hand_requirements_any_of:
        return pattern.starter_card_name in hand_names
    matches = sum(1 for c in hand_names if c in pattern.hand_requirements_any_of)
    return matches >= pattern.hand_requirements_count


def _reaches_any(
    hand_names: list[str],
    patterns: list[ComboPattern],
) -> bool:
    return any(_can_execute(hand_names, p) for p in patterns)


def _remove_first_matching(
    hand_indices: np.ndarray,
    mask: np.ndarray,
) -> np.ndarray:
    """Remove the first hand-index whose deck-slot is True in mask."""
    keep = np.ones(hand_indices.shape, dtype=bool)
    for i, idx in enumerate(hand_indices):
        if mask[idx]:
            keep[i] = False
            break
    return hand_indices[keep]


def run(
    decklist: Decklist,
    patterns: list[ComboPattern],
    cards_by_name: dict[str, Card],
    *,
    hands: int = 100_000,
    going_first: bool = True,
    seed: int | None = None,
) -> SimResult:
    started = time.perf_counter()

    deck_card_names = _expand_deck(decklist)
    deck_size = len(deck_card_names)
    hand_size = 5 if going_first else 6

    if deck_size < hand_size:
        raise ValueError(f"Deck has only {deck_size} cards; needs ≥ {hand_size}.")

    (
        is_starter,
        is_extender,
        is_handtrap,
        is_searcher,
        is_engine_core,
    ) = _build_tag_matrix(deck_card_names, cards_by_name)

    # Patterns split by Maxx-C cap and Droll-safety.
    patterns_maxxc_safe = [p for p in patterns if p.special_summon_count <= 2]
    patterns_droll_safe = [p for p in patterns if not p.requires_search_after_starter]

    rng = np.random.default_rng(seed)

    # Sample 100k hands without replacement per hand. Using argpartition over
    # random scores per row is the standard vectorized trick.
    scores = rng.random((hands, deck_size))
    hand_indices_all = np.argpartition(scores, hand_size, axis=1)[:, :hand_size]

    # Vectorized aggregate counts.
    starters_per_hand = is_starter[hand_indices_all].sum(axis=1)
    extenders_per_hand = is_extender[hand_indices_all].sum(axis=1)
    brick_mask = (starters_per_hand == 0) & (extenders_per_hand == 0)

    # Per-hand combo reachability — done in Python because pattern dispatch is
    # data-dependent. 100k * 5-6 lookups * 6 patterns is fast enough.
    reach_base = 0
    reach_ash = 0
    reach_maxxc = 0
    reach_droll = 0
    searcher_or_core = is_searcher | is_engine_core

    for hand_indices in hand_indices_all:
        hand_names = [deck_card_names[i] for i in hand_indices]

        if _reaches_any(hand_names, patterns):
            reach_base += 1

        # Ash: remove first searcher / engine_core.
        ash_indices = _remove_first_matching(hand_indices, searcher_or_core)
        ash_names = [deck_card_names[i] for i in ash_indices]
        if _reaches_any(ash_names, patterns):
            reach_ash += 1

        # Maxx "C": no cards removed; only patterns with ≤ 2 SS count.
        if _reaches_any(hand_names, patterns_maxxc_safe):
            reach_maxxc += 1

        # Droll: remove first searcher, only droll-safe patterns count.
        droll_indices = _remove_first_matching(hand_indices, is_searcher)
        droll_names = [deck_card_names[i] for i in droll_indices]
        if _reaches_any(droll_names, patterns_droll_safe):
            reach_droll += 1

    efficiency = HandEfficiency(
        brick_rate=float(brick_mask.mean()),
        starter_density=float(starters_per_hand.mean()),
        ash_through_rate=reach_ash / hands,
        maxxc_through_rate=reach_maxxc / hands,
        droll_through_rate=reach_droll / hands,
        sample_size=hands,
    )

    duration_ms = int((time.perf_counter() - started) * 1000)
    return SimResult(efficiency=efficiency, duration_ms=duration_ms)
