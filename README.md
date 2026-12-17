# MCP Bench

A web-based eval harness for Model Context Protocol (MCP) servers.

> **Status:** M3 complete — Anthropic agent loop with tool-use. The agent converts MCP tool schemas to Claude tool specs, drives the tool-use loop end-to-end, and returns a structured `Transcript`. Active development toward M4.

## What works (M3)

- **`run_agent(prompt, mcp_client, ...)`** (`mcp_bench/agent.py`) — drives a Claude model through repeated `messages.create` calls, dispatches every `tool_use` block back through `MCPClient.call_tool`, and returns a `Transcript` with:
  - Full Anthropic messages list (alternating user / assistant turns)
  - `ToolCallRecord` list (tool name, id, arguments, raw MCP result)
  - Cumulative `input_tokens` / `output_tokens`
  - `stop_reason`: `"end_turn"` | `"max_tokens"` | `"stop_sequence"` | `"max_iterations"`
- **`_mcp_tools_to_anthropic`** — converts MCP `inputSchema` (camelCase) to Anthropic `input_schema` (snake_case).
- **`max_iterations` guard** — prevents infinite loops against buggy servers.
- **`run_agent`, `Transcript`, and `ToolCallRecord`** exported from `mcp_bench` package root.
- **4 unit tests** in `tests/test_agent.py` — schema conversion, dataclass construction, defaults; plus a live integration test (skipped without `ANTHROPIC_API_KEY`).

## What works (M2)

- **`MCPClient`** (`mcp_bench/mcp_client.py`) — context-manager class that launches any stdio MCP server as a subprocess and speaks JSON-RPC 2.0 over stdin/stdout. Supports:
  - `initialize` → `notifications/initialized` handshake (MCP protocol version `2024-11-05`)
  - `list_tools()` — returns the server's tool list
  - `call_tool(name, arguments)` — calls a tool and returns the result dict
  - `MCPError` raised on JSON-RPC error responses
- **Toy MCP server** (`tests/servers/toy_server.py`) — pure stdlib server implementing `echo` tool; used as the test fixture (no npm, no network required).
- **5 hermetic unit tests** in `tests/test_mcp_client.py` — all pass offline.

## What works (M1)

- **Installable package** — `pip install -e .` registers the `mcp-bench` CLI entry point via hatchling.
- **Config loader** — `mcp_bench.config.get_config()` reads `ANTHROPIC_API_KEY` from the environment and validates it with a Pydantic `Config` model; raises a clear `EnvironmentError` if unset.
- **`pyproject.toml`** — build backend (hatchling), pinned runtime dependencies (anthropic, pyyaml, pydantic, fastapi, uvicorn, streamlit, rich), and dev extras (pytest ≥ 8.2, ruff ≥ 0.4, black ≥ 24.4).
- **Linting / formatting** — ruff and black configured at 100-character line length; `pytest` pointed at `tests/` with `--import-mode=importlib`.
- **Test scaffold** — `tests/` package with an initial `test_config.py`; CI-ready from day one.
- **MIT license** and `.gitignore`.

## Why it exists

The MCP ecosystem is exploding — there's an MCP server for WhatsApp, Ghidra, Postgres, Blender, Minesweeper. But how do you know an MCP server actually *works* when driven by an agent? Does the agent pick the right tool? Does it recover from bad tool output? Is a new server version regressing? MCP Bench answers those questions. It is to MCP what Postman + Jest are to REST APIs.

## Quickstart

```bash
pip install -e .
export ANTHROPIC_API_KEY=sk-...
mcp-bench run
```

## Architecture

```
          ┌────────────────────────────────────────────┐
          │           Streamlit Dashboard              │
          │  suites · runs · scorecards · trace view   │
          └───────────────────┬────────────────────────┘
                              │ HTTP (FastAPI)
          ┌───────────────────▼────────────────────────┐
          │               FastAPI API                  │
          │  /suites /runs /traces /score /compare     │
          └──┬──────────────┬───────────────┬──────────┘
             │              │               │
     ┌───────▼─────┐ ┌──────▼──────┐ ┌──────▼──────┐
     │ Suite Loader│ │ Agent Runner│ │ LLM Judge   │
     │ (YAML)      │ │ (Anthropic) │ │ (Claude)    │
     └─────────────┘ └──────┬──────┘ └─────────────┘
                            │ stdio JSON-RPC
                     ┌──────▼──────┐
                     │  MCP Server │
                     │ (subprocess)│
                     └─────────────┘
                            │
                     ┌──────▼──────┐
                     │   SQLite    │
                     │ runs/traces │
                     └─────────────┘
```

## Eval philosophy

MCP Bench uses an LLM-as-judge approach: each task carries a natural-language rubric that a second Claude call scores after the run. This catches semantic correctness that rigid assertion-based tests miss. Rubrics coexist with optional `must_contain` assertions for hard correctness checks, and every run captures a full tool-call trace so you can inspect exactly what the agent did.

## Roadmap

- **M2** ✅ — MCP stdio transport client (JSON-RPC subprocess)
- **M3** ✅ — Anthropic agent loop with tool-use
- **M4** — YAML eval suite loader + schema
- **M5** — SQLite persistence (runs, traces, scores)
- **M6** — LLM-as-judge grader
- **M7** — FastAPI backend (`/suites`, `/runs`, `/traces`, `/score`)
- **M8** — Streamlit dashboard (scorecard, trace timeline)
- **M9** — Example suites (filesystem-MCP, toy MCP) + docs
