"""Pydantic models for YAML eval suites and loader."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel


class Task(BaseModel):
    id: str
    prompt: str
    rubric: str
    expected_tool_calls: list[str] | None = None  # tool names that MUST appear
    must_contain: list[str] | None = None          # substrings in final assistant text


class EvalSuite(BaseModel):
    name: str
    description: str = ""
    server: list[str] | None = None  # optional default command; CLI --server overrides
    tasks: list[Task]


def load_suite(path: str | Path) -> EvalSuite:
    """Load and validate a YAML eval suite from *path*."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return EvalSuite.model_validate(raw)
