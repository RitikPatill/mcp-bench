"""Suite runner: executes every task in an EvalSuite against a live MCP server."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from mcp_bench.agent import Transcript, run_agent
from mcp_bench.judge import judge_task
from mcp_bench.mcp_client import MCPClient
from mcp_bench.models import Run, Score, Suite
from mcp_bench.store import DEFAULT_DB_PATH, Store
from mcp_bench.suite import EvalSuite, Task

if TYPE_CHECKING:
    pass


@dataclass
class TaskResult:
    task: Task
    run: Run
    transcript: Transcript
    passed: bool  # LLM-judge verdict (M6+)


def _extract_final_text(transcript: Transcript) -> str:
    """Return the last assistant message as plain text."""
    for msg in reversed(transcript.messages):
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    parts.append(block.get("text", ""))
            return " ".join(parts)
    return ""


def _check_assertions(task: Task, transcript: Transcript) -> bool:
    """Check must_contain (case-insensitive) and expected_tool_calls."""
    if task.must_contain:
        final_text = _extract_final_text(transcript).lower()
        for substring in task.must_contain:
            if substring.lower() not in final_text:
                return False

    if task.expected_tool_calls:
        called_tools = {tc.tool_name for tc in transcript.tool_calls}
        for tool_name in task.expected_tool_calls:
            if tool_name not in called_tools:
                return False

    return True


def run_suite(
    suite: EvalSuite,
    server_command: list[str],
    *,
    model: str = "claude-haiku-4-5-20251001",
    store: Store | None = None,
    db_path: str | Path | None = None,
) -> list[TaskResult]:
    """Execute every task in *suite* against an MCP server, persist results, return TaskResults."""
    if store is None:
        resolved_path = db_path if db_path is not None else DEFAULT_DB_PATH
        store = Store(resolved_path)
        store.migrate()

    suite_record = Suite(name=suite.name, description=suite.description)
    store.upsert_suite(suite_record)

    results: list[TaskResult] = []

    with MCPClient(server_command) as client:
        for task in suite.tasks:
            run = Run(
                suite_id=suite_record.id,
                server_command=server_command,
                model=model,
            )
            store.create_run(run)

            transcript = run_agent(
                task.prompt,
                client,
                model=model,
                store=store,
                run_id=run.id,
            )

            # Assertion check is kept as an informational log; the LLM judge is authoritative.
            assertions_passed = _check_assertions(task, transcript)

            judge = judge_task(task, transcript, model=model)

            store.upsert_score(
                Score(
                    run_id=run.id,
                    task_id=task.id,
                    passed=judge["passed"],
                    score=judge["score"],
                    reasoning=judge["reasoning"],
                )
            )

            # Refresh run to pick up token counts and status written by run_agent
            refreshed_run = store.get_run(run.id)
            assert refreshed_run is not None

            results.append(TaskResult(task=task, run=refreshed_run, transcript=transcript, passed=judge["passed"]))

    return results
