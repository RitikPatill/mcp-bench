# MCP Bench

A web-based eval harness for Model Context Protocol (MCP) servers.

> **Status:** M1 complete — package scaffold, config loader, and dev toolchain in place. Active development toward M2.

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

- **M2** — MCP stdio transport client (JSON-RPC subprocess)
- **M3** — Anthropic agent loop with tool-use
- **M4** — YAML eval suite loader + schema
- **M5** — SQLite persistence (runs, traces, scores)
- **M6** — LLM-as-judge grader
- **M7** — FastAPI backend (`/suites`, `/runs`, `/traces`, `/score`)
- **M8** — Streamlit dashboard (scorecard, trace timeline)
- **M9** — Example suites (filesystem-MCP, toy MCP) + docs
