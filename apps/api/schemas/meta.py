"""MetaSnapshot - backed by a MongoDB time-series collection.

timeField: snapshot_date, metaField: archetype, granularity: hours
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from apps.api.schemas.tags import Tier


class MetaSnapshot(BaseModel):
    snapshot_date: datetime
    archetype: str
    tier: Tier
    representation_pct: float
    source: Literal["Yugiohtopdecks", "MasterDuelMeta", "Seeded"]
    tournament_count: int = 0
