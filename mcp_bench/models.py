"""Pydantic data models for MCP Bench suites, runs, trace events, and scores."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.utcnow()


class Suite(BaseModel):
    id: str = Field(default_factory=_uuid)
    name: str
    description: str = ""
    created_at: datetime = Field(default_factory=_now)


class Run(BaseModel):
    id: str = Field(default_factory=_uuid)
    suite_id: str | None = None
    server_command: list[str]
    model: str
    system_prompt: str | None = None
    started_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None
    status: str = "running"  # "running" | "done" | "error"
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str = "end_turn"


class TraceEvent(BaseModel):
    id: str = Field(default_factory=_uuid)
    run_id: str
    seq: int
    event_type: str  # "llm_turn" | "tool_use" | "tool_result"
    timestamp: datetime = Field(default_factory=_now)
    duration_ms: float | None = None
    payload: dict[str, Any]
    input_tokens: int = 0   # populated for llm_turn only
    output_tokens: int = 0  # populated for llm_turn only


class Score(BaseModel):
    id: str = Field(default_factory=_uuid)
    run_id: str
    task_id: str | None = None
    passed: bool
    score: int  # 1-5
    reasoning: str
    created_at: datetime = Field(default_factory=_now)
