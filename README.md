# EndBoard

Agentic Yu-Gi-Oh! deckbuilder for the **OCG (Japanese) current meta**. Paste a card name; get back a 40-card decklist, one canonical combo line, a concrete end board, and a real Monte Carlo hand-efficiency report — with a visible audit trail of every agent step.

Hackathon submission. License: MIT.

> **Status (MVP).** The full hero flow runs end-to-end against curated seed data without GCP / Atlas credentials. Real Vertex AI + MongoDB Atlas wire-in is a config flip — the agent tool surface is already MCP-shaped.

## What is interesting

- **Multi-agent system**: Planner → Ingestor → Matcher → Builder → Combo → Simulator. Every step is logged to a `missions` document and streamed over SSE so the audit trail is visible in real time.
- **Reasoning core**: Gemini 3 (`gemini-3-pro` for reasoning, `gemini-3-flash` for tagging) via Vertex AI Agent Builder.
- **Persistence**: MongoDB Atlas, accessed by agents **only** through the MongoDB MCP server. Three meaningful MongoDB usages:
  - **Hybrid retrieval**: vector search on `cards.effect_embedding` + Atlas Search on names / effect text.
  - **`$graphLookup`** on archetype synergy edges (`splashable_engines`) — surfaces, e.g., the Fiendsmith engine bridging Snake-Eye and Yubel.
  - **Time-series collection** `meta_snapshots` (`timeField: snapshot_date, metaField: archetype, granularity: hours`) backing the trend chart on the About page.
- **Monte Carlo**: 100,000 opening hands with per-handtrap through-rates for **Ash Blossom**, **Maxx "C"**, **Droll & Lock Bird** — pure numpy, runs in ~600ms per archetype.
- **Deterministic rule validator**: catches LLM combo hallucinations against curated `opt_tags`, summon-condition tables, and chain-speed annotations.

## Architecture

```
[Next.js UI] -> [FastAPI /analyze SSE] -> [Planner agent (Gemini 3)]
                                       |
              +------------------------+--------------------------+
              |          |          |          |          |
         [Ingestor] [Matcher] [Builder]  [Combo]   [Simulator: numpy]
              |          |          |          |
              +----------+----------+----------+
                                   |
              [MongoDB MCP server -- SSE -- separate service]
                                   |
              [MongoDB Atlas -- M0, AWS Tokyo]
              cards | archetypes | combo_patterns |
              decklists | meta_snapshots (TS) | missions
```

The full mission history (plan, tool calls with timestamps, agent transitions, final report) is visible at `/missions` in the UI.

## Run it locally

Prereqs: Python 3.11+, Node 24+, pnpm, [`uv`](https://github.com/astral-sh/uv).

```bash
git clone <this repo>
cd endboard
cp .env.example .env       # defaults work in mock mode; no credentials needed

# API
uv venv --python 3.11 .venv
uv pip install -e .
.venv/bin/python -m uvicorn apps.api.main:app --reload --port 8000

# Frontend (separate terminal)
cd apps/web
pnpm install
pnpm dev
```

Open http://localhost:3000.

The system runs in **mock mode** by default — all MongoDB reads resolve through `apps/api/tools/seed_loader.py` against the curated seed in `data/seed/`. No GCP project, no Atlas cluster, no API keys required.

### Switching to live mode

When you have an Atlas cluster + GCP project ready:

1. Fill in `MONGODB_URI`, `GOOGLE_CLOUD_PROJECT`, and `GOOGLE_APPLICATION_CREDENTIALS` in `.env`.
2. Set `ENDBOARD_MODE=live`.
3. Run the MongoDB MCP server (see `docker-compose.yml` for the SSE entrypoint).
4. Run the ingestion scripts in `data/ingest_scripts/` (added in build-order step 3).

The agent tool surface (`apps/api/tools/mongo_mcp.py`) already has the live-mode method signatures — they raise `NotImplementedError` until wired.

### docker-compose

```bash
docker compose up --build
```

Brings up `api`, `web`, and `mcp-mongo` together. The `mcp-mongo` image / entrypoint is pinned with a TODO until the official MongoDB MCP server image is confirmed.

## Tests

```bash
.venv/bin/python -m pytest tests/ -v
```

17 deterministic tests covering:

- The Monte Carlo simulator (toy decks with known rates, performance budget < 2s, sanity bounds for each seeded archetype).
- The rule validator (every curated combo pattern passes; intentionally broken combos for HOPT-double-use, summon-condition violation, and Speed-1-off-turn all fail with the right reason).

LLM outputs are *not* tested — see the "no tests for LLM outputs" rule in `CLAUDE.md`.

## Project layout

```
endboard/
├── README.md
├── LICENSE                                       MIT
├── CLAUDE.md                                     hard rules for Claude / agents
├── docker-compose.yml                            api + web + mcp-mongo
├── pyproject.toml                                uv-managed, hatchling backend
├── apps/
│   ├── api/
│   │   ├── main.py                               FastAPI endpoints (SSE /analyze, /missions, /cards, /archetypes, /meta/trend)
│   │   ├── config.py                             single source of truth for model IDs
│   │   ├── missions_store.py                     in-memory mission cache (Atlas-backed in live mode)
│   │   ├── agents/
│   │   │   ├── planner.py                        top-level router + plan dispatcher
│   │   │   ├── ingestor.py                       card resolution + tagging
│   │   │   ├── matcher.py                        archetype ranking with $graphLookup + meta weighting
│   │   │   ├── builder.py                        40-card draft from curated reference lists
│   │   │   ├── combo.py                          combo retrieval + validator gating
│   │   │   ├── simulator.py                      thin wrapper around the Monte Carlo runner
│   │   │   └── audit.py                          tool-call timing + SSE event fanout
│   │   ├── tools/
│   │   │   ├── mongo_mcp.py                      ONLY way agents talk to MongoDB
│   │   │   ├── ygoprodeck.py                     external card API (mock fallback to seed)
│   │   │   ├── embeddings.py                     Vertex AI text-embedding-004 (mock fallback)
│   │   │   ├── meta_scraper.py                   weekly meta_snapshots scrape (cron, post-MVP)
│   │   │   └── seed_loader.py                    JSON -> Pydantic, mock-mode source
│   │   ├── validators/
│   │   │   └── rules.py                          OPT/HOPT, summon-condition, chain-speed checks
│   │   ├── schemas/                              Pydantic models matching MongoDB doc shapes
│   │   └── sim/
│   │       └── monte_carlo.py                    pure numpy, 100k hands + 3 handtrap passes
│   └── web/                                      Next.js 16 + React 19 + Tailwind 4
│       ├── app/
│       │   ├── page.tsx                          Analyze view (live SSE)
│       │   ├── missions/page.tsx                 history list
│       │   ├── missions/[id]/page.tsx            full audit trail
│       │   └── about/page.tsx                    architecture + meta trend chart
│       └── components/
│           ├── AnalyzeForm.tsx                   client SSE consumer
│           ├── Nav.tsx
│           └── MetaTrendChart.tsx                pure-SVG line chart against /meta/trend
├── data/
│   ├── seed/                                     curated cards, archetypes, combos, decklists, meta_snapshots
│   └── ingest_scripts/                           Atlas seeding (post-MVP)
└── tests/                                        validator + Monte Carlo only
```

## Curated scope

Three OCG-current-meta archetypes are hand-curated end-to-end (combos, OPT tags, summon conditions, speed tags, recovery tags):

- **Snake-Eye Fiendsmith** (tier 1)
- **Tenpai Dragon** (tier 1)
- **Yubel** (tier 2) — substituted for Ryzeal at build time; swap by editing `data/seed/*.json`

Each archetype has:
- 2 combo patterns (one 1-card baseline, one going-second handtrap-through)
- 3 reference decklists (40 main + 15 extra)
- All cards used in any seeded combo tagged with `opt_tags`, `chain_speed`, `summon_condition`, and `recovers_from_grave`

`meta_snapshots.json` carries 4 weekly snapshots × 5 archetypes leading up to the demo date so the time-series chart shows real movement.

## Non-goals

TCG / Master Duel formats. Historical meta. Tournament prediction. Trading / pricing. General YGO chatbot — off-task queries are routed to a refusal at the Planner.

## License

[MIT](./LICENSE).
