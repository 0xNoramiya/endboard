"""EndBoard API.

Endpoints:
    POST /analyze            SSE stream of the hero flow
    GET  /missions           recent missions
    GET  /missions/{id}      single mission audit trail
    GET  /cards/search?q=    Atlas-Search-style passthrough
    GET  /archetypes         list current-meta archetypes
    GET  /meta/trend         time-series query against meta_snapshots

In mock mode (default) the system runs without Atlas or Vertex AI. Real-mode
wiring lands in step 2 of the build order.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from apps.api import missions_store
from apps.api.agents import AnalyzeReport, AuditLogger, PlannerAgent
from apps.api.config import get_settings
from apps.api.schemas import Mission
from apps.api.tools.mongo_mcp import MongoMCP

settings = get_settings()

app = FastAPI(title="EndBoard API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "version": app.version,
        "mode": MongoMCP().mode,
        "reasoning_model": settings.gemini_reasoning_model,
        "tagging_model": settings.gemini_tagging_model,
        "embedding_model": settings.embedding_model,
    }


# ---------------------------------------------------------------------------
# /analyze - SSE streaming of the hero flow
# ---------------------------------------------------------------------------


class AnalyzeRequest(BaseModel):
    card_name: str | None = None
    card_text: str | None = None


@app.post("/analyze")
async def analyze(req: AnalyzeRequest):
    if not req.card_name and not req.card_text:
        raise HTTPException(
            status_code=400, detail="Provide card_name or card_text."
        )

    queue: asyncio.Queue[tuple[str, Any] | None] = asyncio.Queue()
    audit = AuditLogger(user_query=req.model_dump(exclude_none=True))

    def listener(event: str, data: dict[str, Any]) -> None:
        queue.put_nowait((event, data))

    audit.listeners.append(listener)

    async def run_pipeline():
        try:
            planner = PlannerAgent(MongoMCP(), audit)
            result = await planner.analyze(
                card_name=req.card_name, card_text=req.card_text
            )
            if isinstance(result, AnalyzeReport):
                missions_store.save(result.mission)
                # The "final" event has already been emitted by AuditLogger.finalize;
                # but it contains the placeholder final_result=None. Re-emit with
                # the rich AnalyzeReport.to_dict() so the client can render.
                queue.put_nowait(("report", result.to_dict()))
            else:
                # Mission was returned (refusal path).
                missions_store.save(result)
        except Exception as e:  # pragma: no cover - surface to SSE
            queue.put_nowait(("error", {"message": str(e)}))
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run_pipeline())

    async def event_stream() -> AsyncIterator[dict[str, str]]:
        while True:
            item = await queue.get()
            if item is None:
                break
            event, data = item
            yield {"event": event, "data": json.dumps(data, default=str)}
        await task

    return EventSourceResponse(event_stream())


# ---------------------------------------------------------------------------
# /missions
# ---------------------------------------------------------------------------


@app.get("/missions")
async def list_missions(limit: int = 30) -> list[dict[str, Any]]:
    return [
        {
            "mission_id": m.mission_id,
            "intent": m.intent,
            "user_query": m.user_query,
            "tool_calls": len(m.tool_calls),
            "duration_ms": m.duration_ms,
            "created_at": m.created_at.isoformat(),
            "final_summary": _final_summary(m),
        }
        for m in missions_store.list_recent(limit)
    ]


@app.get("/missions/{mission_id}")
async def get_mission(mission_id: str) -> Mission:
    m = missions_store.get(mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found.")
    return m


def _final_summary(m: Mission) -> str:
    if m.final_result is None:
        return ""
    if "refusal" in m.final_result:
        return "off-topic refusal"
    deck = m.final_result.get("decklist", {})
    combo = m.final_result.get("combo", {})
    return (
        f"{deck.get('archetype', '?')} · "
        f"{combo.get('pattern', {}).get('signature', '?')}"
    )


# ---------------------------------------------------------------------------
# /cards
# ---------------------------------------------------------------------------


@app.get("/cards/search")
async def cards_search(q: str = Query(..., min_length=1), limit: int = 10):
    mcp = MongoMCP()
    hits = mcp.atlas_search_cards(q, limit=limit)
    return [
        {
            "konami_id": c.konami_id,
            "name_en": c.name_en,
            "name_jp": c.name_jp,
            "card_type": c.card_type,
            "attribute": c.attribute,
            "race": c.race,
            "level": c.level,
            "atk": c.atk,
            "archetypes": c.archetypes,
            "mechanical_tags": [t.value for t in c.mechanical_tags],
        }
        for c in hits
    ]


# ---------------------------------------------------------------------------
# /archetypes
# ---------------------------------------------------------------------------


@app.get("/archetypes")
async def archetypes():
    mcp = MongoMCP()
    out = []
    for a in mcp.list_archetypes():
        out.append(
            {
                "name": a.name,
                "ocg_tier": a.ocg_tier.value,
                "core_cards": a.core_cards,
                "typical_end_board": a.typical_end_board,
                "weaknesses": a.weaknesses,
            }
        )
    return out


# ---------------------------------------------------------------------------
# /meta/trend - time-series query against meta_snapshots
# ---------------------------------------------------------------------------


@app.get("/meta/trend")
async def meta_trend(archetype: str | None = None):
    mcp = MongoMCP()
    snaps = mcp.query_meta_snapshots(archetype=archetype)
    return [
        {
            "snapshot_date": s.snapshot_date.isoformat(),
            "archetype": s.archetype,
            "tier": s.tier.value,
            "representation_pct": s.representation_pct,
            "source": s.source,
            "tournament_count": s.tournament_count,
        }
        for s in snaps
    ]
