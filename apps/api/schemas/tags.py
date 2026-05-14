"""Fixed tag enums. Do not let the LLM invent new tags at runtime."""

from enum import StrEnum


class MechanicalTag(StrEnum):
    starter = "starter"
    extender = "extender"
    searcher = "searcher"
    recycler = "recycler"
    negate_monster = "negate_monster"
    negate_spell_trap = "negate_spell_trap"
    omni_negate = "omni_negate"
    non_targeting_removal = "non_targeting_removal"
    targeting_removal = "targeting_removal"
    floodgate = "floodgate"
    handtrap = "handtrap"
    going_second_breaker = "going_second_breaker"
    tuner = "tuner"
    non_tuner = "non_tuner"
    engine_core = "engine_core"
    side_card = "side_card"
    boss_monster = "boss_monster"


class OptTag(StrEnum):
    """OPT/HOPT classification for the Rule Validator.

    Applied by hand to cards in the curated archetype seed.
    Non-curated cards default to `none`.
    """

    opt_effect = "opt_effect"
    hopt_name = "hopt_name"
    opt_summon = "opt_summon"
    none = "none"


class ChainSpeed(StrEnum):
    speed_1 = "speed_1"
    speed_2 = "speed_2"


class OcgStatus(StrEnum):
    unlimited = "unlimited"
    semi_limited = "semi_limited"
    limited = "limited"
    forbidden = "forbidden"


class Tier(StrEnum):
    tier_1 = "tier_1"
    tier_2 = "tier_2"
    rogue = "rogue"


class Handtrap(StrEnum):
    ash_blossom = "ash_blossom"
    maxx_c = "maxx_c"
    droll_lock_bird = "droll_lock_bird"
