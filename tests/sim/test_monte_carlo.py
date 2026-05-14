"""Deterministic tests for the Monte Carlo simulator.

Two flavors:
- A small hand-counted deck where expected rates are known.
- A 100k-hand pass over a seeded Snake-Eye list, checked for ballpark sanity
  and the < 2s performance budget from the brief.
"""

from __future__ import annotations

import pytest

from apps.api.schemas import (
    Card,
    ComboPattern,
    ComboStep,
    Decklist,
    DeckSlot,
    EndBoardPiece,
    MechanicalTag,
)
from apps.api.sim.monte_carlo import run
from apps.api.tools.seed_loader import (
    cards_by_name,
    combos_by_archetype,
    decklists_by_archetype,
)


def _toy_card(name: str, tags: list[MechanicalTag]) -> Card:
    return Card(
        konami_id=hash(name) & 0xFFFFFF,
        name_en=name,
        name_jp=name,
        card_type="monster",
        mechanical_tags=tags,
    )


def _toy_pattern(
    name_set: list[str],
    *,
    ss_count: int = 1,
    needs_search: bool = False,
) -> ComboPattern:
    return ComboPattern(
        signature=f"toy-{name_set[0]}",
        archetype="Toy",
        required_roles=[MechanicalTag.starter],
        starter_card_name=name_set[0],
        steps=[ComboStep(order=1, description="Summon starter.", chain_block=False)],
        resulting_board=[
            EndBoardPiece(card_name="Toy Boss", location="main_monster_zone")
        ],
        hand_requirements_any_of=name_set,
        hand_requirements_count=1,
        special_summon_count=ss_count,
        requires_search_after_starter=needs_search,
    )


def test_toy_deck_all_starters_zero_brick_rate():
    """A deck of pure starters can never brick."""
    starter = _toy_card("Toy Starter", [MechanicalTag.starter])
    deck = Decklist(
        name="all starters",
        archetype="Toy",
        main=[DeckSlot(card_name="Toy Starter", count=40)],
        extra=[],
    )
    res = run(
        deck,
        [_toy_pattern(["Toy Starter"])],
        {"Toy Starter": starter},
        hands=1_000,
        seed=1,
    )
    assert res.efficiency.brick_rate == 0.0
    assert res.efficiency.starter_density == pytest.approx(5.0)
    assert res.efficiency.ash_through_rate == pytest.approx(1.0)


def test_toy_deck_all_dead_cards_full_brick():
    """A deck of cards with no relevant tags must brick 100%."""
    dud = _toy_card("Dud", [])
    deck = Decklist(
        name="all duds",
        archetype="Toy",
        main=[DeckSlot(card_name="Dud", count=40)],
        extra=[],
    )
    res = run(
        deck,
        [_toy_pattern(["Toy Starter"])],
        {"Dud": dud},
        hands=1_000,
        seed=1,
    )
    assert res.efficiency.brick_rate == 1.0
    assert res.efficiency.starter_density == 0.0
    assert res.efficiency.ash_through_rate == 0.0


def test_maxxc_filters_high_ss_patterns():
    """A pattern with SS > 2 must not count toward maxxc_through_rate."""
    starter = _toy_card("Toy Starter", [MechanicalTag.starter])
    deck = Decklist(
        name="all starters",
        archetype="Toy",
        main=[DeckSlot(card_name="Toy Starter", count=40)],
        extra=[],
    )
    high_ss = _toy_pattern(["Toy Starter"], ss_count=5)
    res = run(
        deck, [high_ss], {"Toy Starter": starter}, hands=500, seed=2
    )
    assert res.efficiency.maxxc_through_rate == 0.0

    low_ss = _toy_pattern(["Toy Starter"], ss_count=2)
    res2 = run(
        deck, [low_ss], {"Toy Starter": starter}, hands=500, seed=2
    )
    assert res2.efficiency.maxxc_through_rate == 1.0


def test_droll_disables_search_dependent_patterns():
    """A pattern that needs subsequent searches must not count under Droll."""
    starter = _toy_card("Toy Starter", [MechanicalTag.starter])
    deck = Decklist(
        name="all starters",
        archetype="Toy",
        main=[DeckSlot(card_name="Toy Starter", count=40)],
        extra=[],
    )
    needs_search = _toy_pattern(["Toy Starter"], needs_search=True)
    res = run(
        deck, [needs_search], {"Toy Starter": starter}, hands=500, seed=3
    )
    assert res.efficiency.droll_through_rate == 0.0

    droll_safe = _toy_pattern(["Toy Starter"], needs_search=False)
    res2 = run(
        deck, [droll_safe], {"Toy Starter": starter}, hands=500, seed=3
    )
    assert res2.efficiency.droll_through_rate == 1.0


def test_ash_removes_first_searcher():
    """A deck of pure searchers means Ash always pops the first one;
    the remaining 4 hand slots are still searchers, so combo still reachable."""
    searcher = _toy_card(
        "Toy Searcher",
        [MechanicalTag.starter, MechanicalTag.searcher],
    )
    deck = Decklist(
        name="all searchers",
        archetype="Toy",
        main=[DeckSlot(card_name="Toy Searcher", count=40)],
        extra=[],
    )
    pattern = _toy_pattern(["Toy Searcher"])
    res = run(
        deck, [pattern], {"Toy Searcher": searcher}, hands=500, seed=4
    )
    assert res.efficiency.ash_through_rate == 1.0


@pytest.mark.parametrize("archetype", ["Snake-Eye Fiendsmith", "Tenpai Dragon", "Yubel"])
def test_seeded_archetypes_meet_perf_and_sanity(archetype: str):
    """100k-hand pass against real seeded decklists.

    Asserts: brick_rate sane, runtime < 2s, every metric in [0, 1].
    """
    decklists = decklists_by_archetype()[archetype]
    deck = decklists[0]
    patterns = combos_by_archetype()[archetype]
    cards = cards_by_name()

    res = run(deck, patterns, cards, hands=100_000, seed=42)
    eff = res.efficiency

    assert 0.0 <= eff.brick_rate <= 1.0
    assert 0.0 <= eff.ash_through_rate <= 1.0
    assert 0.0 <= eff.maxxc_through_rate <= 1.0
    assert 0.0 <= eff.droll_through_rate <= 1.0
    assert eff.starter_density >= 0.0
    # A real meta deck should brick well under 25%.
    assert eff.brick_rate < 0.25, f"{archetype}: brick_rate {eff.brick_rate}"
    # Performance budget from the brief.
    assert res.duration_ms < 2000, f"{archetype}: {res.duration_ms}ms"
