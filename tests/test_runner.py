"""Tests for mcp_bench.runner — offline unit tests + optional integration test."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from mcp_bench.agent import Transcript, ToolCallRecord
from mcp_bench.runner import _check_assertions, _extract_final_text
from mcp_bench.suite import Task


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _task(**kwargs) -> Task:
    defaults = {"id": "t1", "prompt": "p", "rubric": "r"}
    defaults.update(kwargs)
    return Task(**defaults)


def _transcript(messages: list[dict] | None = None, tool_calls: list[ToolCallRecord] | None = None) -> Transcript:
    return Transcript(
        prompt="p",
        messages=messages or [],
        tool_calls=tool_calls or [],
    )


# ---------------------------------------------------------------------------
# _extract_final_text
# ---------------------------------------------------------------------------

def test_extract_final_text_text_block():
    transcript = _transcript(messages=[
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": [{"type": "text", "text": "world"}]},
    ])
    assert _extract_final_text(transcript) == "world"


def test_extract_final_text_string_content():
    transcript = _transcript(messages=[
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "plain string response"},
    ])
    assert _extract_final_text(transcript) == "plain string response"


def test_extract_final_text_empty_messages():
    transcript = _transcript(messages=[])
    assert _extract_final_text(transcript) == ""


# ---------------------------------------------------------------------------
# _check_assertions
# ---------------------------------------------------------------------------

def test_check_assertions_no_constraints():
    task = _task()
    transcript = _transcript()
    assert _check_assertions(task, transcript) is True


def test_check_assertions_must_contain_pass():
    task = _task(must_contain=["hello world"])
    transcript = _transcript(messages=[
        {"role": "assistant", "content": "I said hello world to you."},
    ])
    assert _check_assertions(task, transcript) is True


def test_check_assertions_must_contain_fail():
    task = _task(must_contain=["hello world"])
    transcript = _transcript(messages=[
        {"role": "assistant", "content": "I said nothing interesting."},
    ])
    assert _check_assertions(task, transcript) is False


def test_check_assertions_must_contain_case_insensitive():
    task = _task(must_contain=["Hello"])
    transcript = _transcript(messages=[
        {"role": "assistant", "content": "the answer is hello"},
    ])
    assert _check_assertions(task, transcript) is True


def test_check_assertions_expected_tools_pass():
    task = _task(expected_tool_calls=["echo"])
    tool_calls = [ToolCallRecord(tool_name="echo", tool_use_id="1", arguments={}, result={})]
    transcript = _transcript(tool_calls=tool_calls)
    assert _check_assertions(task, transcript) is True


def test_check_assertions_expected_tools_fail():
    task = _task(expected_tool_calls=["echo"])
    transcript = _transcript(tool_calls=[])
    assert _check_assertions(task, transcript) is False


# ---------------------------------------------------------------------------
# Integration test (requires API key + toy server)
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="no ANTHROPIC_API_KEY")
def test_run_suite_toy_server(tmp_path):
    from mcp_bench.runner import run_suite
    from mcp_bench.store import Store
    from mcp_bench.suite import EvalSuite, Task

    toy_server = str(Path(__file__).parent / "servers" / "toy_server.py")
    server_cmd = [sys.executable, toy_server]

    suite = EvalSuite(
        name="integration-test",
        tasks=[Task(id="echo_hi", prompt="Use the echo tool to echo 'hi'.", rubric="agent echoed hi")],
    )

    db_path = tmp_path / "test.db"
    store = Store(db_path)
    store.migrate()

    results = run_suite(suite, server_cmd, store=store)

    assert len(results) == 1
    result = results[0]
    assert result.run.status == "done"
    assert len(result.transcript.tool_calls) >= 1
    scores = store.get_scores(result.run.id)
    assert len(scores) == 1
