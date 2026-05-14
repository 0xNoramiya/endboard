"""YGOPRODeck API lookup with mock fallback to seed data."""

from __future__ import annotations

import os
from typing import Any

import httpx

from apps.api.config import get_settings
from apps.api.schemas import Card
from apps.api.tools.seed_loader import cards_by_name


def lookup_card(name: str) -> Card | None:
    """Look up a card by name.

    In mock / offline mode (default for demo), reads from the curated seed.
    In live mode, calls YGOPRODeck's `cardinfo.php` and normalizes the response
    into a Card. Card embeddings + OCG status would be enriched later.
    """
    mode = os.getenv("ENDBOARD_MODE", "mock")
    if mode == "mock":
        index = cards_by_name()
        if name in index:
            return index[name]
        # case-insensitive contains match
        lowered = name.lower()
        for k, v in index.items():
            if lowered in k.lower():
                return v
        return None

    settings = get_settings()
    url = f"{settings.ygoprodeck_api_base}/cardinfo.php"
    with httpx.Client(timeout=10.0) as client:
        resp = client.get(url, params={"name": name})
        if resp.status_code != 200:
            return None
        payload = resp.json()
        data = payload.get("data") or []
        if not data:
            return None
        raw = data[0]
        return _normalize(raw)


def _normalize(raw: dict[str, Any]) -> Card:
    """Translate YGOPRODeck's shape into our Card. Tags/OPT stay empty for
    non-curated cards; the Ingestor agent fills mechanical tags downstream."""
    return Card(
        konami_id=raw.get("id", 0),
        name_en=raw.get("name", ""),
        name_jp=raw.get("name_jp", raw.get("name", "")),
        card_type=_card_type(raw.get("type", "")),
        attribute=raw.get("attribute"),
        race=raw.get("race"),
        level=raw.get("level"),
        atk=raw.get("atk"),
        def_=raw.get("def"),
        effect_text_en=raw.get("desc", ""),
    )


def _card_type(t: str) -> str:
    t_lower = t.lower()
    if "monster" in t_lower:
        return "monster"
    if "spell" in t_lower:
        return "spell"
    if "trap" in t_lower:
        return "trap"
    return "monster"
