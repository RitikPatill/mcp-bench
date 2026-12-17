"""Anthropic agent loop that drives an MCP server through tool-use rounds."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import anthropic

from mcp_bench.mcp_client import MCPClient


@dataclass
class ToolCallRecord:
    tool_name: str
    tool_use_id: str
    arguments: dict
    result: dict  # raw MCP content dict returned by call_tool


@dataclass
class Transcript:
    prompt: str
    messages: list[dict]  # full Anthropic messages list (alternating user/assistant)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str = "end_turn"  # "end_turn" | "max_tokens" | "stop_sequence" | "max_iterations"


def _mcp_tools_to_anthropic(mcp_tools: list[dict]) -> list[dict]:
    """Convert MCP tool schemas to Anthropic tool specs.

    MCP emits ``inputSchema`` (camelCase); Anthropic requires ``input_schema``
    (snake_case). Everything else (name, description, the JSON Schema body) is
    passed through verbatim.
    """
    result = []
    for tool in mcp_tools:
        entry: dict[str, Any] = {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "input_schema": tool["inputSchema"],
        }
        result.append(entry)
    return result


def run_agent(
    prompt: str,
    mcp_client: MCPClient,
    *,
    model: str = "claude-haiku-4-5-20251001",
    max_tokens: int = 4096,
    system: str | None = None,
    max_iterations: int = 10,
) -> Transcript:
    """Run an agent loop against *mcp_client* for the given *prompt*.

    Returns a :class:`Transcript` with the full message history, every tool
    call record, cumulative token counts, and the final stop reason.
    """
    client = anthropic.Anthropic()

    mcp_tools = mcp_client.list_tools()
    anthropic_tools = _mcp_tools_to_anthropic(mcp_tools)

    messages: list[dict] = [{"role": "user", "content": prompt}]
    tool_calls: list[ToolCallRecord] = []
    input_tokens = 0
    output_tokens = 0
    stop_reason = "end_turn"

    create_kwargs: dict[str, Any] = dict(
        model=model,
        max_tokens=max_tokens,
        tools=anthropic_tools,
        messages=messages,
    )
    if system:
        create_kwargs["system"] = system

    for _ in range(max_iterations):
        response = client.messages.create(**create_kwargs)

        input_tokens += response.usage.input_tokens
        output_tokens += response.usage.output_tokens

        # Append assistant turn — SDK objects must be serialised to plain dicts
        # so that subsequent create() calls accept the messages list.
        assistant_content = []
        for block in response.content:
            if block.type == "text":
                assistant_content.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                assistant_content.append(
                    {
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    }
                )
        messages.append({"role": "assistant", "content": assistant_content})

        stop_reason = response.stop_reason  # type: ignore[assignment]

        if response.stop_reason != "tool_use":
            break

        # Dispatch every tool_use block and collect results
        tool_result_blocks = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            mcp_result = mcp_client.call_tool(block.name, block.input)
            tool_calls.append(
                ToolCallRecord(
                    tool_name=block.name,
                    tool_use_id=block.id,
                    arguments=block.input,
                    result=mcp_result,
                )
            )
            tool_result_blocks.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(mcp_result),
                }
            )

        messages.append({"role": "user", "content": tool_result_blocks})
        # Update messages in kwargs for next iteration
        create_kwargs["messages"] = messages
    else:
        # Loop exhausted without a natural break
        stop_reason = "max_iterations"

    return Transcript(
        prompt=prompt,
        messages=messages,
        tool_calls=tool_calls,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        stop_reason=stop_reason,
    )
