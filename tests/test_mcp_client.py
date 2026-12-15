"""Unit tests for MCPClient against the bundled toy MCP server."""

from __future__ import annotations

import pathlib
import sys

import pytest

from mcp_bench.mcp_client import MCPClient, MCPError

TOY_SERVER = [
    sys.executable,
    str(pathlib.Path(__file__).parent / "servers" / "toy_server.py"),
]


def test_initialize():
    with MCPClient(TOY_SERVER) as client:
        assert client.server_info["name"] == "toy-server"


def test_list_tools():
    with MCPClient(TOY_SERVER) as client:
        tools = client.list_tools()
        assert len(tools) == 1
        assert tools[0]["name"] == "echo"


def test_call_tool_echo():
    with MCPClient(TOY_SERVER) as client:
        result = client.call_tool("echo", {"text": "hello"})
        assert result["content"][0]["text"] == "hello"


def test_mcp_error_on_unknown_tool():
    with MCPClient(TOY_SERVER) as client:
        with pytest.raises(MCPError):
            client.call_tool("nonexistent", {})


def test_context_manager_cleans_up():
    client = MCPClient(TOY_SERVER)
    with client:
        proc = client._proc
    assert proc.returncode is not None
