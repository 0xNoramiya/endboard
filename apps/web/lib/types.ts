export type MechanicalTag =
  | "starter"
  | "extender"
  | "searcher"
  | "recycler"
  | "negate_monster"
  | "negate_spell_trap"
  | "omni_negate"
  | "non_targeting_removal"
  | "targeting_removal"
  | "floodgate"
  | "handtrap"
  | "going_second_breaker"
  | "tuner"
  | "non_tuner"
  | "engine_core"
  | "side_card"
  | "boss_monster";

export type CardSummary = {
  konami_id: number;
  name_en: string;
  name_jp: string;
  card_type: string;
  attribute: string | null;
  race: string | null;
  level: number | null;
  atk: number | null;
  archetypes: string[];
  mechanical_tags: MechanicalTag[];
};

export type Archetype = {
  name: string;
  ocg_tier: "tier_1" | "tier_2" | "rogue";
  core_cards: string[];
  typical_end_board: string[];
  weaknesses: string[];
};

export type MetaSnapshot = {
  snapshot_date: string;
  archetype: string;
  tier: "tier_1" | "tier_2" | "rogue";
  representation_pct: number;
  source: string;
  tournament_count: number;
};

export type ToolCallEvent = {
  timestamp: string;
  tool_name: string;
  args: Record<string, unknown>;
  result_summary: string;
  duration_ms: number;
};

export type PlannedStep = {
  order: number;
  agent: string;
  intent: string;
};

export type AnalyzeReport = {
  card: {
    name_en: string;
    name_jp: string;
    card_type: string;
    attribute: string | null;
    race: string | null;
    level: number | null;
    atk: number | null;
    def: number | null;
    effect_text_en: string;
    mechanical_tags: MechanicalTag[];
    archetypes: string[];
  };
  matches: { archetype: string; score: number; rationale: string[] }[];
  decklist: {
    name: string;
    archetype: string;
    main: { card_name: string; count: number; role_justification: string | null }[];
    extra: { card_name: string; count: number }[];
    side: { card_name: string; count: number }[];
    hand_efficiency: {
      brick_rate: number;
      starter_density: number;
      ash_through_rate: number;
      maxxc_through_rate: number;
      droll_through_rate: number;
      sample_size: number;
    } | null;
  };
  combo: {
    pattern: {
      signature: string;
      archetype: string;
      starter_card_name: string;
      steps: {
        order: number;
        description: string;
        uses_card_name: string | null;
        chain_block: boolean;
        effect_label: string | null;
      }[];
      resulting_board: {
        card_name: string;
        location: string;
        negates: string[];
      }[];
      hand_traps_disrupted_by: string[];
      special_summon_count: number;
    };
    validation: {
      ok: boolean;
      failures: { step: number; card: string | null; reason: string }[];
    };
  };
  efficiency: {
    brick_rate: number;
    starter_density: number;
    ash_through_rate: number;
    maxxc_through_rate: number;
    droll_through_rate: number;
    sample_size: number;
  };
  mission_id: string;
};

export type MissionSummary = {
  mission_id: string;
  intent: string;
  user_query: { card_name?: string | null; card_text?: string | null };
  tool_calls: number;
  duration_ms: number;
  created_at: string;
  final_summary: string;
};

export type Mission = {
  mission_id: string;
  user_query: { card_name?: string | null; card_text?: string | null };
  intent: string | null;
  plan: PlannedStep[];
  tool_calls: ToolCallEvent[];
  final_result: AnalyzeReport | { refusal: string } | null;
  duration_ms: number;
  created_at: string;
};
