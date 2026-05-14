"""Create MongoDB Atlas indexes for EndBoard.

    python -m data.ingest_scripts.indexes

Builds:
    - Vector Search index on cards.effect_embedding (cosine, 768 dims to
      match text-embedding-004).
    - Atlas Search index on cards.name_en / name_jp / effect_text_en.
    - Standard indexes on cards.konami_id (unique), cards.archetypes,
      cards.ocg_status.
    - Standard index on combo_patterns.signature, decklists.archetype.

Time-series collections (meta_snapshots) get their automatic indexes on
creation — nothing to do here for those.

Requires an Atlas cluster (M0 is fine). Search-index creation is async on
Atlas; the script reports submission, not completion.
"""

from __future__ import annotations

import sys

from pymongo import ASCENDING, MongoClient
from pymongo.operations import SearchIndexModel

from apps.api.config import get_settings

EMBEDDING_DIMS = 768  # text-embedding-004


def _connect():
    settings = get_settings()
    if not settings.mongodb_uri:
        sys.exit("MONGODB_URI is not set — fill it in .env first.")
    client = MongoClient(settings.mongodb_uri)
    return client, client[settings.mongodb_db]


def _standard_indexes(db) -> list[str]:
    created = []
    created.append(
        db.cards.create_index([("konami_id", ASCENDING)], unique=True)
    )
    created.append(db.cards.create_index([("archetypes", ASCENDING)]))
    created.append(db.cards.create_index([("ocg_status", ASCENDING)]))
    created.append(db.cards.create_index([("mechanical_tags", ASCENDING)]))
    created.append(
        db.combo_patterns.create_index([("signature", ASCENDING)], unique=True)
    )
    created.append(db.combo_patterns.create_index([("archetype", ASCENDING)]))
    created.append(db.decklists.create_index([("archetype", ASCENDING)]))
    created.append(db.archetypes.create_index([("name", ASCENDING)], unique=True))
    return created


def _vector_index(db) -> str:
    model = SearchIndexModel(
        definition={
            "fields": [
                {
                    "type": "vector",
                    "path": "effect_embedding",
                    "numDimensions": EMBEDDING_DIMS,
                    "similarity": "cosine",
                },
                {"type": "filter", "path": "archetypes"},
                {"type": "filter", "path": "ocg_status"},
            ]
        },
        name="card_effect_vector_index",
        type="vectorSearch",
    )
    return db.cards.create_search_index(model)


def _atlas_search_index(db) -> str:
    model = SearchIndexModel(
        definition={
            "mappings": {
                "dynamic": False,
                "fields": {
                    "name_en": {"type": "string", "analyzer": "lucene.standard"},
                    "name_jp": {"type": "string", "analyzer": "lucene.kuromoji"},
                    "effect_text_en": {
                        "type": "string",
                        "analyzer": "lucene.english",
                    },
                },
            }
        },
        name="card_text_search_index",
        type="search",
    )
    return db.cards.create_search_index(model)


def main() -> None:
    client, db = _connect()
    try:
        standard = _standard_indexes(db)
        print(f"standard indexes created: {standard}")

        try:
            vec = _vector_index(db)
            print(f"vector search index submitted: {vec}")
        except Exception as e:  # noqa: BLE001 - report and continue
            print(f"vector index skipped/failed: {e}")

        try:
            txt = _atlas_search_index(db)
            print(f"atlas search index submitted: {txt}")
        except Exception as e:  # noqa: BLE001
            print(f"atlas search index skipped/failed: {e}")

        print(
            "note: Atlas search/vector indexes build asynchronously — "
            "check the Atlas UI for READY status."
        )
    finally:
        client.close()


if __name__ == "__main__":
    main()
