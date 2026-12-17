"""Tests for mcp_bench.agent — schema conversion, dataclasses, and live loop."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from mcp_bench.agent import Transcript, ToolCallRecord, _mcp_tools_to_anthropic

# ---------------------------------------------------------------------------
# Pure-unit tests (no API key, no subprocess)
# ---------------------------------------------------------------------------

def test_mcp_tools_to_anthropic_basic():
    mcp_tools = [
        {
            "name": "echo",
            "description": "Echoes input",
            "inputSchema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        }
    ]
    result = _mcp_tools_to_anthropic(mcp_tools)
    assert len(result) == 1
    tool = result[0]
    assert tool["name"] == "echo"
    assert tool["description"] == "Echoes input"
    # camelCase key must be renamed
    assert "input_schema" in tool
    assert "inputSchema" not in tool
    # JSON Schema body must be passed through verbatim
    assert tool["input_schema"]["properties"]["text"] == {"type": "string"}


def test_mcp_tools_to_anthropic_multiple():
    mcp_tools = [
        {
            "name": "add",
            "description": "Adds two numbers",
            "inputSchema": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}},
        },
        {
            "name": "noop",
            "description": "",
            "inputSchema": {"type": "object", "properties": {}},
        },
    ]
    result = _mcp_tools_to_anthropic(mcp_tools)
    assert [t["name"] for t in result] == ["add", "noop"]
    for t in result:
        assert "input_schema" in t
        assert "inputSchema" not in t


def test_transcript_dataclass():
    tc = ToolCallRecord(
        tool_name="echo",
        tool_use_id="tu_123",
        arguments={"text": "hi"},
        result={"content": [{"type": "text", "text": "hi"}]},
    )
    assert tc.tool_name == "echo"
    assert tc.arguments["text"] == "hi"

    tr = Transcript(
        prompt="say hi",
        messages=[{"role": "user", "content": "say hi"}],
        tool_calls=[tc],
        input_tokens=10,
        output_tokens=20,
        stop_reason="end_turn",
    )
    assert tr.input_tokens == 10
    assert tr.stop_reason == "end_turn"
    assert tr.tool_calls[0].tool_use_id == "tu_123"


def test_transcript_defaults():
    tr = Transcript(prompt="hi", messages=[])
    assert tr.tool_calls == []
    assert tr.input_tokens == 0
    assert tr.output_tokens == 0
    assert tr.stop_reason == "end_turn"


# ---------------------------------------------------------------------------
# Live integration test (requires ANTHROPIC_API_KEY)
# ---------------------------------------------------------------------------

TOY_SERVER = Path(__file__).parent / "servers" / "toy_server.py"


@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY not set",
)
@pytest.mark.timeout(60)
def test_run_agent_live():
    from mcp_bench.agent import run_agent
    from mcp_bench.mcp_client import MCPClient

    command = [sys.executable, str(TOY_SERVER)]
    with MCPClient(command) as client:
        transcript = run_agent(
            "Please use the echo tool to echo the text 'hello'.",
            client,
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
        )

    assert transcript.stop_reason in {"end_turn", "max_tokens"}
    assert transcript.input_tokens > 0
    assert transcript.output_tokens > 0

    # Agent must have called the echo tool
    assert len(transcript.tool_calls) >= 1
    assert transcript.tool_calls[0].tool_name == "echo"

    # Final assistant message should contain "hello"
    final_msg = transcript.messages[-1]
    assert final_msg["role"] == "assistant"
    final_text = " ".join(
        block["text"] for block in final_msg["content"] if block.get("type") == "text"
    )
    assert "hello" in final_text.lower()
