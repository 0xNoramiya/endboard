"""Audit logger shared by every agent.

Wraps each tool call with timing + serialized args/result, persisting them
into a Mission. The /analyze SSE stream also emits these as events.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from apps.api.schemas import Mission, PlannedStep, ToolCall


@dataclass
class AuditLogger:
    mission_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    user_query: dict[str, Any] = field(default_factory=dict)
    plan: list[PlannedStep] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    started_at: float = field(default_factory=time.perf_counter)
    listeners: list[Callable[[str, dict[str, Any]], None]] = field(default_factory=list)

    def emit(self, event: str, data: dict[str, Any]) -> None:
        for fn in self.listeners:
            fn(event, data)

    def set_plan(self, steps: list[PlannedStep]) -> None:
        self.plan = steps
        self.emit("plan", {"steps": [s.model_dump() for s in steps]})

    @contextmanager
    def tool_call(self, tool_name: str, args: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """Wraps a tool call with timing + audit trail.

        Caller must assign the result summary into the yielded dict under
        the `summary` key before exiting the context.
        """
        started = time.perf_counter()
        bucket: dict[str, Any] = {"summary": ""}
        try:
            yield bucket
        finally:
            duration_ms = int((time.perf_counter() - started) * 1000)
            tc = ToolCall(
                timestamp=datetime.utcnow(),
                tool_name=tool_name,
                args=args,
                result_summary=str(bucket.get("summary") or ""),
                duration_ms=duration_ms,
            )
            self.tool_calls.append(tc)
            self.emit("tool_call", tc.model_dump(mode="json"))

    def finalize(
        self,
        intent: str,
        final_result: dict[str, Any] | None,
    ) -> Mission:
        duration_ms = int((time.perf_counter() - self.started_at) * 1000)
        mission = Mission(
            mission_id=self.mission_id,
            user_query=self.user_query,
            intent=intent,  # type: ignore[arg-type]
            plan=self.plan,
            tool_calls=self.tool_calls,
            final_result=final_result,
            duration_ms=duration_ms,
        )
        self.emit("final", mission.model_dump(mode="json"))
        return mission
