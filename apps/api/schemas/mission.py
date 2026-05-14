"""Mission audit log. Every /analyze run gets one Mission document."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

PlannedIntent = Literal[
    "card_analysis",
    "board_break",
    "gap_check",
    "off_topic_refusal",
]


class ToolCall(BaseModel):
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    tool_name: str
    args: dict[str, Any] = Field(default_factory=dict)
    result_summary: str
    duration_ms: int = 0


class PlannedStep(BaseModel):
    order: int
    agent: str
    intent: str


class Mission(BaseModel):
    mission_id: str
    user_query: dict[str, Any]
    intent: PlannedIntent | None = None
    plan: list[PlannedStep] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    final_result: dict[str, Any] | None = None
    duration_ms: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)
