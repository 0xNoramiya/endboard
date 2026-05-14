"""Meta-snapshot scraper.

In live mode this would scrape Yugiohtopdecks / Master Duel Meta on a weekly
cron and write `meta_snapshots` rows to MongoDB.

For the hackathon demo we ship pre-seeded snapshots in
data/seed/meta_snapshots.json and skip the scrape. The function below is
left as a typed entry point for the cron in step 4 of post-MVP.
"""

from __future__ import annotations

from datetime import datetime

from apps.api.schemas import MetaSnapshot


def scrape_latest() -> list[MetaSnapshot]:
    # TODO: implement Yugiohtopdecks scrape per the build-order step 4 follow-up.
    # For MVP, return [] so callers fall back to the seeded snapshots.
    _ = datetime.utcnow()
    return []
