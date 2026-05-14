# EndBoard - agent context

Agentic Yu-Gi-Oh! deckbuilder. **OCG JP, current meta only.**

## Stack

- Python 3.11 + FastAPI (`apps/api`)
- Next.js + TypeScript + Tailwind (`apps/web`)
- Vertex AI Agent Builder + Gemini 3 for agent reasoning
- MongoDB Atlas (M0, AWS Tokyo) via the **MongoDB MCP server only** for agent access
- numpy Monte Carlo simulator (deterministic, not LLM)

## Hard rules

- Agents access MongoDB **only** through MCP tools. Non-agent code (ingestion scripts, Monte Carlo simulator if it reads data) may use `pymongo` directly.
- Combo patterns are **retrieved and adapted**, never generated from scratch at runtime.
- Mechanical-tag and OPT-tag enums are **fixed**. Do not let the LLM invent new tags at runtime.
- Monte Carlo numbers are **computed**, not generated.
- **Ask before adding any dependency** beyond what is already in `pyproject.toml` or `apps/web/package.json`.
- **Ask before changing the schema** once seed data is loaded.
- Model strings live in `apps/api/config.py` only. Do not hardcode anywhere else.
- Do not parse OPT/HOPT from effect text. Use the curated `opt_tags` field.
- When uncertain about a YGO rules interpretation, **ask the user**.

## Non-goals

TCG / Master Duel formats. Historical meta. Tournament prediction. Pricing.
General YGO chatbot - refuse off-task queries.
Effect-text parsing for once-per-turn enforcement.

## Tests

Only test deterministic logic: validator rules, Monte Carlo math.
Do not write tests for LLM outputs.

## Curated seed scope

Exactly **3 OCG-current-meta archetypes**. Three, not five. For each: 2 combo patterns, canonical end board, 3 reference decklists, plus hand-tagged `opt_tags`, summon conditions, speed tags, recovery tags for every card that appears in any seeded combo.

## Build order (see README for detail)

1. Repo skeleton, LICENSE, .env.example, docker-compose -- **in progress**
2. MongoDB Atlas + MCP server connection end-to-end
3. YGOPRODeck ingestion -> seed `cards`, embeddings, indexes
4. Hand-curate 3-archetype seed data + `meta_snapshots`
5. Monte Carlo simulator with three handtrap passes
6. Rule validator with OPT-tag + summon-condition lookup
7. Ingestor + Matcher agents
8. Builder + Combo + Simulator agents
9. Planner orchestration + `missions` audit log
10. Frontend Analyze view
11. Frontend Mission history view + About page meta trend chart
12. Polish, demo recording, README, submission form
