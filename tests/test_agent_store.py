"""Integration test: run_agent writes trace events to Store.

Skipped unless ANTHROPIC_API_KEY is set in the environment.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest

from mcp_bench.models import Run
from mcp_bench.store import Store

TOY_SERVER = Path(__file__).parent / "servers" / "toy_server.py"


@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY not set",
)
@pytest.mark.timeout(60)
def test_run_agent_writes_trace(tmp_path):
    from mcp_bench.agent import run_agent
    from mcp_bench.mcp_client import MCPClient

    store = Store(tmp_path / "test.db")
    store.migrate()

    run = Run(
        id=str(uuid.uuid4()),
        server_command=[sys.executable, str(TOY_SERVER)],
        model="claude-haiku-4-5-20251001",
    )
    store.create_run(run)

    command = [sys.executable, str(TOY_SERVER)]
    with MCPClient(command) as client:
        transcript = run_agent(
            "Please use the echo tool to echo the text 'hello'.",
            client,
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
            store=store,
            run_id=run.id,
        )

    # Transcript is correct
    assert transcript.stop_reason in {"end_turn", "max_tokens"}
    assert transcript.input_tokens > 0
    assert transcript.output_tokens > 0
    assert len(transcript.tool_calls) >= 1
    assert transcript.tool_calls[0].tool_name == "echo"

    # Store has trace events
    events = store.get_events(run.id)
    assert len(events) >= 2  # at least one llm_turn + one tool_use

    event_types = [e.event_type for e in events]
    assert "llm_turn" in event_types
    assert "tool_use" in event_types

    # Sequences are contiguous and ordered
    seqs = [e.seq for e in events]
    assert seqs == list(range(len(events)))

    # LLM turn events have token counts
    llm_events = [e for e in events if e.event_type == "llm_turn"]
    assert all(e.input_tokens > 0 for e in llm_events)
    assert all(e.output_tokens > 0 for e in llm_events)

    # Run row was updated with final state
    updated_run = store.get_run(run.id)
    assert updated_run is not None
    assert updated_run.status == "done"
    assert updated_run.input_tokens > 0
    assert updated_run.output_tokens > 0
    assert updated_run.finished_at is not None
