"""Seed MongoDB Atlas from the curated data/seed/ JSON.

    python -m data.ingest_scripts.ingest [--enrich] [--drop]

Steps:
    1. Connect to Atlas (MONGODB_URI from .env).
    2. Load + validate the curated seed via seed_loader.
    3. Optionally enrich card stats from YGOPRODeck (--enrich) without
       overwriting curated mechanical / OPT tags.
    4. Generate effect-text embeddings (text-embedding-004 in live mode).
    5. Upsert into cards / archetypes / combo_patterns / decklists.
    6. Create the meta_snapshots time-series collection and insert snapshots.

This uses pymongo directly. That is allowed: ingestion is a batch job, not
an agent. Agents still go through the MCP server only.

Run `python -m data.ingest_scripts.indexes` afterwards to build the
vector / Atlas Search / standard indexes.
"""

from __future__ import annotations

import argparse
import os
import sys

from pymongo import MongoClient, UpdateOne

from apps.api.config import get_settings
from apps.api.tools import ygoprodeck
from apps.api.tools.embeddings import embed_text
from apps.api.tools.seed_loader import (
    load_archetypes,
    load_cards,
    load_combos,
    load_decklists,
    load_meta_snapshots,
)

META_COLLECTION = "meta_snapshots"


def _connect():
    settings = get_settings()
    if not settings.mongodb_uri:
        sys.exit("MONGODB_URI is not set — fill it in .env before ingesting.")
    client = MongoClient(settings.mongodb_uri)
    return client, client[settings.mongodb_db]


def _upsert_cards(db, *, enrich: bool) -> int:
    cards = load_cards()
    ops: list[UpdateOne] = []
    for card in cards:
        if enrich:
            external = ygoprodeck.lookup_card(card.name_en)
            if external is not None:
                # Fill stats only where the curated card left them blank;
                # never overwrite curated mechanical_tags / opt_tags.
                for fld in ("atk", "def_", "level", "rank", "link", "race",
                            "attribute", "release_set"):
                    if getattr(card, fld) in (None, "") and getattr(
                        external, fld, None
                    ) not in (None, ""):
                        setattr(card, fld, getattr(external, fld))
                if not card.effect_text_en:
                    card.effect_text_en = external.effect_text_en

        if not card.effect_embedding:
            card.effect_embedding = embed_text(
                card.effect_text_en or card.name_en
            )

        doc = card.model_dump(by_alias=True, mode="json")
        ops.append(
            UpdateOne({"konami_id": card.konami_id}, {"$set": doc}, upsert=True)
        )
    if ops:
        db.cards.bulk_write(ops)
    return len(ops)


def _upsert_simple(db, collection: str, docs: list, key: str) -> int:
    ops = [
        UpdateOne({key: d[key]}, {"$set": d}, upsert=True)
        for d in (doc.model_dump(mode="json") for doc in docs)
    ]
    if ops:
        db[collection].bulk_write(ops)
    return len(ops)


def _seed_meta_snapshots(db, *, drop: bool) -> int:
    existing = set(db.list_collection_names())
    if drop and META_COLLECTION in existing:
        db[META_COLLECTION].drop()
        existing.discard(META_COLLECTION)
    if META_COLLECTION not in existing:
        db.create_collection(
            META_COLLECTION,
            timeseries={
                "timeField": "snapshot_date",
                "metaField": "archetype",
                "granularity": "hours",
            },
        )
    snaps = [s.model_dump(mode="json") for s in load_meta_snapshots()]
    # Time-series collections are insert-only; clear via drop above for re-runs.
    if snaps:
        db[META_COLLECTION].insert_many(snaps)
    return len(snaps)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed MongoDB Atlas from data/seed/.")
    parser.add_argument(
        "--enrich",
        action="store_true",
        help="Enrich card stats from YGOPRODeck (needs ENDBOARD_MODE=live).",
    )
    parser.add_argument(
        "--drop",
        action="store_true",
        help="Drop the meta_snapshots time-series collection before reseeding.",
    )
    args = parser.parse_args()

    client, db = _connect()
    try:
        n_cards = _upsert_cards(db, enrich=args.enrich)
        n_arch = _upsert_simple(db, "archetypes", load_archetypes(), "name")
        n_combo = _upsert_simple(
            db, "combo_patterns", load_combos(), "signature"
        )
        n_deck = _upsert_simple(db, "decklists", load_decklists(), "name")
        n_meta = _seed_meta_snapshots(db, drop=args.drop)
    finally:
        client.close()

    print(
        f"seeded: {n_cards} cards, {n_arch} archetypes, {n_combo} combo patterns, "
        f"{n_deck} decklists, {n_meta} meta snapshots"
    )
    print("next: python -m data.ingest_scripts.indexes")


if __name__ == "__main__":
    # Ensure live-mode enrichment hits the real API.
    if "--enrich" in sys.argv and os.getenv("ENDBOARD_MODE") != "live":
        print("warning: --enrich without ENDBOARD_MODE=live falls back to seed data")
    main()
