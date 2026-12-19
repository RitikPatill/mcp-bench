"""Unit tests for mcp_bench.suite — no API key required."""

from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from mcp_bench.suite import EvalSuite, Task, load_suite


def _write_yaml(tmp_path, data: dict) -> str:
    p = tmp_path / "suite.yaml"
    p.write_text(yaml.dump(data), encoding="utf-8")
    return str(p)


def test_load_suite_basic(tmp_path):
    data = {
        "name": "basic-suite",
        "tasks": [
            {"id": "t1", "prompt": "do something", "rubric": "did it do something?"},
        ],
    }
    suite = load_suite(_write_yaml(tmp_path, data))
    assert suite.name == "basic-suite"
    assert len(suite.tasks) == 1
    assert suite.tasks[0].id == "t1"
    assert suite.tasks[0].prompt == "do something"
    assert suite.tasks[0].rubric == "did it do something?"


def test_load_suite_optional_fields(tmp_path):
    data = {
        "name": "full-suite",
        "description": "A full suite",
        "server": ["python", "toy_server.py"],
        "tasks": [
            {
                "id": "t1",
                "prompt": "echo hello",
                "rubric": "agent echoed hello",
                "expected_tool_calls": ["echo"],
                "must_contain": ["hello"],
            }
        ],
    }
    suite = load_suite(_write_yaml(tmp_path, data))
    assert suite.description == "A full suite"
    assert suite.server == ["python", "toy_server.py"]
    assert suite.tasks[0].expected_tool_calls == ["echo"]
    assert suite.tasks[0].must_contain == ["hello"]


def test_load_suite_defaults(tmp_path):
    data = {
        "name": "minimal",
        "tasks": [{"id": "t1", "prompt": "p", "rubric": "r"}],
    }
    suite = load_suite(_write_yaml(tmp_path, data))
    assert suite.description == ""
    assert suite.server is None
    assert suite.tasks[0].expected_tool_calls is None
    assert suite.tasks[0].must_contain is None


def test_load_suite_missing_name_raises(tmp_path):
    data = {
        "tasks": [{"id": "t1", "prompt": "p", "rubric": "r"}],
    }
    with pytest.raises(ValidationError):
        load_suite(_write_yaml(tmp_path, data))


def test_load_suite_missing_rubric_raises(tmp_path):
    data = {
        "name": "suite",
        "tasks": [{"id": "t1", "prompt": "p"}],
    }
    with pytest.raises(ValidationError):
        load_suite(_write_yaml(tmp_path, data))
