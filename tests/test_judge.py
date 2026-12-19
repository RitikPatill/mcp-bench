"""Offline unit tests for mcp_bench.judge (no live API key required)."""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from mcp_bench.agent import Transcript, ToolCallRecord
from mcp_bench.judge import JudgeResult, _format_transcript, judge_task
from mcp_bench.suite import Task

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_transcript(messages: list[dict]) -> Transcript:
    return Transcript(prompt="test", messages=messages)


def _make_task(rubric: str = "The agent should complete the task.") -> Task:
    return Task(id="t1", prompt="Do something useful.", rubric=rubric)


def _make_mock_response(tool_input: dict | None) -> MagicMock:
    """Build a mock Anthropic messages.create response."""
    response = MagicMock()
    if tool_input is not None:
        block = MagicMock()
        block.type = "tool_use"
        block.name = "submit_score"
        block.input = tool_input
        response.content = [block]
    else:
        # Return only a text block — no tool_use
        block = MagicMock()
        block.type = "text"
        block.text = "I think it looks good."
        response.content = [block]
    return response


# ---------------------------------------------------------------------------
# _format_transcript tests
# ---------------------------------------------------------------------------

def test_format_transcript_string_content():
    t = _make_transcript([{"role": "user", "content": "hello"}])
    result = _format_transcript(t)
    assert "[USER]: hello" in result


def test_format_transcript_tool_use_block():
    t = _make_transcript([
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "tu1", "name": "read_file", "input": {"path": "/tmp/x"}},
            ],
        }
    ])
    result = _format_transcript(t)
    assert "TOOL_USE" in result
    assert "read_file" in result


def test_format_transcript_tool_result_block():
    t = _make_transcript([
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "tu1", "content": '{"ok": true}'},
            ],
        }
    ])
    result = _format_transcript(t)
    assert "TOOL_RESULT" in result


def test_format_transcript_mixed_content():
    """Text blocks and tool_use blocks in the same assistant turn are both rendered."""
    t = _make_transcript([
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Let me read that file."},
                {"type": "tool_use", "id": "tu2", "name": "read_file", "input": {"path": "/a"}},
            ],
        }
    ])
    result = _format_transcript(t)
    assert "Let me read that file." in result
    assert "TOOL_USE" in result


# ---------------------------------------------------------------------------
# judge_task tests
# ---------------------------------------------------------------------------

@patch("mcp_bench.judge.anthropic.Anthropic")
@patch("mcp_bench.judge.get_config")
def test_judge_task_happy_path(mock_get_config, mock_anthropic_cls):
    """judge_task returns the parsed JudgeResult on a normal tool_use response."""
    mock_get_config.return_value = SimpleNamespace(anthropic_api_key="sk-test")
    mock_client = MagicMock()
    mock_anthropic_cls.return_value = mock_client
    mock_client.messages.create.return_value = _make_mock_response(
        {"passed": True, "score": 4, "reasoning": "good"}
    )

    result = judge_task(_make_task(), _make_transcript([{"role": "user", "content": "hi"}]))

    assert result["passed"] is True
    assert result["score"] == 4
    assert result["reasoning"] == "good"


@patch("mcp_bench.judge.anthropic.Anthropic")
@patch("mcp_bench.judge.get_config")
def test_judge_task_fallback(mock_get_config, mock_anthropic_cls):
    """judge_task returns the fallback when no tool_use block is in the response."""
    mock_get_config.return_value = SimpleNamespace(anthropic_api_key="sk-test")
    mock_client = MagicMock()
    mock_anthropic_cls.return_value = mock_client
    mock_client.messages.create.return_value = _make_mock_response(None)

    result = judge_task(_make_task(), _make_transcript([{"role": "user", "content": "hi"}]))

    assert result["passed"] is False
    assert result["score"] == 1
    assert "judge did not return structured output" in result["reasoning"]


@patch("mcp_bench.judge.anthropic.Anthropic")
@patch("mcp_bench.judge.get_config")
def test_judge_task_uses_temperature_zero(mock_get_config, mock_anthropic_cls):
    """messages.create is always called with temperature=0."""
    mock_get_config.return_value = SimpleNamespace(anthropic_api_key="sk-test")
    mock_client = MagicMock()
    mock_anthropic_cls.return_value = mock_client
    mock_client.messages.create.return_value = _make_mock_response(
        {"passed": True, "score": 3, "reasoning": "ok"}
    )

    judge_task(_make_task(), _make_transcript([{"role": "user", "content": "hi"}]))

    _, kwargs = mock_client.messages.create.call_args
    assert kwargs.get("temperature") == 0


# ---------------------------------------------------------------------------
# Optional live integration test
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY")
def test_judge_task_live():
    """Live end-to-end test: returns a valid JudgeResult with score in [1, 5]."""
    task = Task(
        id="live-t1",
        prompt="What is 2 + 2?",
        rubric="The agent should answer that 2 + 2 equals 4.",
    )
    transcript = _make_transcript([
        {"role": "user", "content": "What is 2 + 2?"},
        {"role": "assistant", "content": "2 + 2 is 4."},
    ])
    result = judge_task(task, transcript)
    assert isinstance(result["passed"], bool)
    assert isinstance(result["score"], int)
    assert 1 <= result["score"] <= 5
    assert isinstance(result["reasoning"], str)
    assert len(result["reasoning"]) > 0
