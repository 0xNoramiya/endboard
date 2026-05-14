"""In-memory mission store.

Real persistence lands when MongoDB is wired up in step 2 of the build order.
For the demo we keep the last N missions in process memory.
"""

from __future__ import annotations

from collections import OrderedDict
from threading import Lock

from apps.api.schemas import Mission

_LOCK = Lock()
_STORE: OrderedDict[str, Mission] = OrderedDict()
_MAX = 200


def save(mission: Mission) -> None:
    with _LOCK:
        _STORE[mission.mission_id] = mission
        while len(_STORE) > _MAX:
            _STORE.popitem(last=False)


def get(mission_id: str) -> Mission | None:
    with _LOCK:
        return _STORE.get(mission_id)


def list_recent(limit: int = 30) -> list[Mission]:
    with _LOCK:
        return list(_STORE.values())[-limit:][::-1]
