# MCP Bench

A web-based eval harness for Model Context Protocol (MCP) servers.

> **Status:** M7 complete — FastAPI backend + Streamlit dashboard. Run `mcp-bench ui` to open the web dashboard on :8501 backed by an API on :8000.

## What works (M7)

- **FastAPI API** (`mcp_bench/api.py`) — REST endpoints for suites, runs, traces, scores, job polling, and two-run comparison. All state served from the SQLite store. `POST /runs` spawns a background thread and returns a `job_id` immediately; poll `GET /jobs/{job_id}` for status.
- **Streamlit dashboard** (`mcp_bench/dashboard.py`) — five pages via sidebar navigation:
  - **Run Suite** — pick a YAML path + server command, click Run, watch live job polling with spinner.
  - **Run History** — interactive dataframe of all runs; click a row to select for Scorecard/Trace.
  - **Scorecard** — per-run pass/fail table with ⭐ scores and reasoning, summary metrics.
  - **Trace Viewer** — colour-coded event bubbles (blue = LLM turn, orange = tool use, green = tool result) with token counts and latencies.
  - **Compare** — side-by-side two-run diff table with Δ column highlighted green/red.
- **`mcp-bench ui` CLI command** — starts FastAPI via `uvicorn` in a daemon thread then launches Streamlit as a subprocess; Ctrl-C stops both.
- **10 offline unit tests** in `tests/test_api.py` — all GET endpoints, seeded data, compare diff shape, 404 paths; pass without an API key in < 2 s.

## What works (M6)

- **LLM-as-judge grader** (`mcp_bench/judge.py`) — `judge_task(task, transcript)` calls Claude at temperature 0 with a structured `submit_score` tool, returning a `JudgeResult` TypedDict with `passed` (bool), `score` (1–5), and `reasoning` (str).
- **Rubric-driven scoring** — the judge prompt instructs Claude to use the full 1–5 scale (3 = acceptable, 5 = exemplary, not the default), and explicitly guards against position bias (favouring early tool calls).
- **Guaranteed structured output** — `tool_choice={"type": "any"}` forces at least one tool call, eliminating regex-parsing fragility. A defensive fallback handles the unreachable no-tool-call case.
- **Runner integration** — `run_suite()` now calls `judge_task` after every agent run; the LLM verdict replaces the previous assertion-only score. `_check_assertions` is kept as an informational helper.
- **7 offline unit tests** in `tests/test_judge.py` — `_format_transcript` coverage for string content, tool_use, tool_result, and mixed blocks; `judge_task` happy-path, fallback, and temperature-zero enforcement; all pass without an API key. One live integration test (skipped without `ANTHROPIC_API_KEY`).

## What works (M5)

- **YAML eval suite format** (`mcp_bench/suite.py`) — `Task` and `EvalSuite` Pydantic models with `prompt`, `rubric`, optional `expected_tool_calls`, and `must_contain` fields. `load_suite(path)` validates via `yaml.safe_load`.
- **Suite runner** (`mcp_bench/runner.py`) — `run_suite()` opens one `MCPClient` subprocess per suite, runs every task through the agent loop, persists a `Run` and `Score` per task, and returns `TaskResult` dataclasses.
- **`mcp-bench run` CLI** (`mcp_bench/cli.py`) — `typer`-based CLI with `--server`, `--model`, `--db` options; prints a Rich table of Task ID / Status / Tools Called / Tokens and a final pass count.
- **Example suites** in `suites/` — `toy_suite.yaml` (bundled echo server, no network) and `filesystem_suite.yaml` (`@modelcontextprotocol/server-filesystem`).
- **15 offline unit tests** across `tests/test_suite.py` and `tests/test_runner.py` — loader validation, assertion helpers, edge cases; all pass without an API key.

## What works (M4)

- **Pydantic models** (`mcp_bench/models.py`) — `Suite`, `Run`, `TraceEvent`, `Score`; UUID defaults, UTC datetime defaults, no ORM.
- **SQLite repository** (`mcp_bench/store.py`) — `Store` class with `migrate()` (idempotent), CRUD for all four tables. Database defaults to `~/.mcp-bench/bench.db`. All datetimes as ISO-8601 strings; `payload` as JSON text; autocommit mode.
- **Instrumented agent** (`mcp_bench/agent.py`) — `run_agent()` accepts optional `store` and `run_id`; emits one `TraceEvent` per LLM turn (with per-turn `input_tokens`/`output_tokens` and `duration_ms`), one per `tool_use` dispatch, and one per `tool_result`. On completion updates the `Run` row with final token counts and `finished_at`.
- **12 unit tests** in `tests/test_store.py` — schema migration idempotency, run CRUD, trace event ordering, suite upsert, score upsert, `suite_id` filter — all pass offline (no API key).
- **Integration test** in `tests/test_agent_store.py` — verifies a live `run_agent` call writes `llm_turn` and `tool_use` events with correct token counts and updates the `Run` row; skipped without `ANTHROPIC_API_KEY`.
- **Package re-exports** — `Suite`, `Run`, `TraceEvent`, `Score`, `Store` available from `mcp_bench` root.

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

# Run the toy echo suite (no npm required)
mcp-bench run suites/toy_suite.yaml --server "python tests/servers/toy_server.py"

# Run the filesystem suite (requires Node / npx)
mcp-bench run suites/filesystem_suite.yaml \
  --server "npx -y @modelcontextprotocol/server-filesystem /tmp"

# Open the web dashboard
mcp-bench ui
# → Streamlit on http://localhost:8501, API on http://localhost:8000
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
- **M4** ✅ — Trace capture + SQLite store (Pydantic models, repository layer, instrumented agent)
- **M5** ✅ — YAML eval suite loader + `mcp-bench run` CLI
- **M6** ✅ — LLM-as-judge grader
- **M7** ✅ — FastAPI backend + Streamlit dashboard (`mcp-bench ui`)
- **M8** — Example suites (filesystem-MCP, toy MCP) + docs
- **M9** — CI integration, OpenAI model support
