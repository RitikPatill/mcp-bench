"""MCP Bench CLI — entry point for the mcp-bench command."""

from __future__ import annotations

import shlex
from pathlib import Path

import typer

from mcp_bench.store import DEFAULT_DB_PATH

app = typer.Typer(name="mcp-bench", help="Eval harness for MCP servers.")


@app.command()
def run(
    suite_path: Path = typer.Argument(..., help="Path to YAML eval suite"),
    server: str | None = typer.Option(
        None,
        "--server",
        "-s",
        help="Server command, e.g. 'python toy_server.py'. Overrides YAML server field.",
    ),
    model: str = typer.Option("claude-haiku-4-5-20251001", "--model", "-m"),
    db: Path | None = typer.Option(None, "--db", help="SQLite DB path (default: ~/.mcp-bench/bench.db)"),
) -> None:
    """Run an eval suite against an MCP server and print a results table."""
    # Heavy imports kept inside command to keep --help fast
    from rich.console import Console
    from rich.table import Table

    from mcp_bench.runner import run_suite
    from mcp_bench.suite import load_suite

    console = Console()

    eval_suite = load_suite(suite_path)

    server_str = server or (shlex.join(eval_suite.server) if eval_suite.server else None)
    if not server_str:
        typer.echo(
            "Error: provide --server or add a 'server' field to the YAML.", err=True
        )
        raise typer.Exit(1)

    server_cmd = shlex.split(server_str)

    console.print(f"[bold]Running suite:[/bold] {eval_suite.name}")
    console.print(f"[bold]Server:[/bold] {server_str}")
    console.print(f"[bold]Model:[/bold] {model}")
    console.print()

    results = run_suite(eval_suite, server_cmd, model=model, db_path=db)

    table = Table(title=f"Results — {eval_suite.name}")
    table.add_column("Task ID", style="cyan")
    table.add_column("Status")
    table.add_column("Tools Called")
    table.add_column("Tokens", justify="right")

    passed_count = 0
    for result in results:
        status = "[green]PASS[/green]" if result.passed else "[red]FAIL[/red]"
        tools = ", ".join(tc.tool_name for tc in result.transcript.tool_calls) or "—"
        tokens = str(result.run.input_tokens + result.run.output_tokens)
        table.add_row(result.task.id, status, tools, tokens)
        if result.passed:
            passed_count += 1

    console.print(table)
    console.print(f"\n[bold]{passed_count}/{len(results)} tasks passed[/bold]")


@app.command()
def ui(
    port: int = typer.Option(8501, help="Streamlit port"),
    api_port: int = typer.Option(8000, help="FastAPI API port"),
    db: Path = typer.Option(DEFAULT_DB_PATH, help="SQLite DB path"),
) -> None:
    """Start the MCP Bench web dashboard (FastAPI + Streamlit)."""
    import os
    import subprocess
    import threading
    import time

    import uvicorn

    from mcp_bench.api import app as fastapi_app
    from mcp_bench.api import init_store

    init_store(db)

    def _run_api() -> None:
        uvicorn.run(fastapi_app, host="127.0.0.1", port=api_port, log_level="warning")

    t = threading.Thread(target=_run_api, daemon=True)
    t.start()
    time.sleep(1)  # give uvicorn a moment to bind

    dashboard_path = Path(__file__).parent / "dashboard.py"
    env = {
        **os.environ,
        "MCP_BENCH_API_URL": f"http://127.0.0.1:{api_port}",
    }
    subprocess.run(
        ["streamlit", "run", str(dashboard_path), f"--server.port={port}"],
        env=env,
        check=True,
    )
