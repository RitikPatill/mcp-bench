"""Subprocess-based MCP stdio client speaking JSON-RPC 2.0."""

from __future__ import annotations

import json
import subprocess
from typing import Any


class MCPError(Exception):
    pass


class MCPClient:
    def __init__(self, command: list[str], env: dict | None = None) -> None:
        self._command = command
        self._env = env
        self._proc: subprocess.Popen | None = None
        self._next_id = 1
        self._initialized = False
        self.server_info: dict = {}

    # ------------------------------------------------------------------ context manager

    def __enter__(self) -> "MCPClient":
        self.start()
        self.initialize()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        self._proc = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=self._env,
        )

    def initialize(self) -> dict:
        assert not self._initialized, "initialize() already called"
        result = self._send(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "clientInfo": {"name": "mcp-bench", "version": "0.1.0"},
                "capabilities": {},
            },
        )
        self.server_info = result.get("serverInfo", {})
        self._notify("notifications/initialized", {})
        self._initialized = True
        return result

    def list_tools(self) -> list[dict]:
        result = self._send("tools/list", {})
        return result["tools"]

    def call_tool(self, name: str, arguments: dict) -> dict:
        return self._send("tools/call", {"name": name, "arguments": arguments})

    def close(self) -> None:
        if self._proc is None:
            return
        if self._proc.poll() is None:
            try:
                self._proc.stdin.close()
            except Exception:
                pass
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
        self._proc = None

    # ------------------------------------------------------------------ transport

    def _send(self, method: str, params: dict) -> dict:
        msg_id = self._next_id
        self._next_id += 1
        msg = {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params}
        self._proc.stdin.write(json.dumps(msg).encode() + b"\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise MCPError("Server closed stdout unexpectedly")
        response = json.loads(line)
        if "error" in response:
            err = response["error"]
            raise MCPError(f"{err.get('code')}: {err.get('message')}")
        return response["result"]

    def _notify(self, method: str, params: dict) -> None:
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        self._proc.stdin.write(json.dumps(msg).encode() + b"\n")
        self._proc.stdin.flush()
