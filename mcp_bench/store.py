"""SQLite repository layer for MCP Bench suites, runs, trace events, and scores."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from mcp_bench.models import Run, Score, Suite, TraceEvent

DEFAULT_DB_PATH = Path.home() / ".mcp-bench" / "bench.db"

_ISO = "%Y-%m-%dT%H:%M:%S.%f"


def _dt_to_str(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


def _str_to_dt(s: str | None) -> datetime | None:
    if s is None:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return datetime.strptime(s, _ISO)


class Store:
    """Thin SQLite-backed repository for all MCP Bench data."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def migrate(self) -> None:
        """Create all tables if they don't exist (idempotent)."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS suites (
                    id          TEXT PRIMARY KEY,
                    name        TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS runs (
                    id             TEXT PRIMARY KEY,
                    suite_id       TEXT,
                    server_command TEXT NOT NULL,
                    model          TEXT NOT NULL,
                    system_prompt  TEXT,
                    started_at     TEXT NOT NULL,
                    finished_at    TEXT,
                    status         TEXT NOT NULL DEFAULT 'running',
                    input_tokens   INTEGER NOT NULL DEFAULT 0,
                    output_tokens  INTEGER NOT NULL DEFAULT 0,
                    stop_reason    TEXT NOT NULL DEFAULT 'end_turn'
                );

                CREATE TABLE IF NOT EXISTS trace_events (
                    id           TEXT PRIMARY KEY,
                    run_id       TEXT NOT NULL,
                    seq          INTEGER NOT NULL,
                    event_type   TEXT NOT NULL,
                    timestamp    TEXT NOT NULL,
                    duration_ms  REAL,
                    payload      TEXT NOT NULL,
                    input_tokens  INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS scores (
                    id         TEXT PRIMARY KEY,
                    run_id     TEXT NOT NULL,
                    task_id    TEXT,
                    passed     INTEGER NOT NULL,
                    score      INTEGER NOT NULL,
                    reasoning  TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)

    # ------------------------------------------------------------------
    # Suites
    # ------------------------------------------------------------------

    def upsert_suite(self, suite: Suite) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO suites (id, name, description, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    description=excluded.description
                """,
                (suite.id, suite.name, suite.description, _dt_to_str(suite.created_at)),
            )

    def get_suite(self, suite_id: str) -> Suite | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM suites WHERE id=?", (suite_id,)).fetchone()
        if row is None:
            return None
        return Suite(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            created_at=_str_to_dt(row["created_at"]),  # type: ignore[arg-type]
        )

    def list_suites(self) -> list[Suite]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM suites ORDER BY created_at").fetchall()
        return [
            Suite(
                id=r["id"],
                name=r["name"],
                description=r["description"],
                created_at=_str_to_dt(r["created_at"]),  # type: ignore[arg-type]
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------

    def create_run(self, run: Run) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs
                    (id, suite_id, server_command, model, system_prompt,
                     started_at, finished_at, status, input_tokens, output_tokens, stop_reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.suite_id,
                    json.dumps(run.server_command),
                    run.model,
                    run.system_prompt,
                    _dt_to_str(run.started_at),
                    _dt_to_str(run.finished_at),
                    run.status,
                    run.input_tokens,
                    run.output_tokens,
                    run.stop_reason,
                ),
            )

    def update_run(self, run: Run) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE runs SET
                    suite_id=?, server_command=?, model=?, system_prompt=?,
                    started_at=?, finished_at=?, status=?,
                    input_tokens=?, output_tokens=?, stop_reason=?
                WHERE id=?
                """,
                (
                    run.suite_id,
                    json.dumps(run.server_command),
                    run.model,
                    run.system_prompt,
                    _dt_to_str(run.started_at),
                    _dt_to_str(run.finished_at),
                    run.status,
                    run.input_tokens,
                    run.output_tokens,
                    run.stop_reason,
                    run.id,
                ),
            )

    def get_run(self, run_id: str) -> Run | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            return None
        return self._row_to_run(row)

    def list_runs(self, suite_id: str | None = None) -> list[Run]:
        with self._connect() as conn:
            if suite_id is not None:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE suite_id=? ORDER BY started_at", (suite_id,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM runs ORDER BY started_at").fetchall()
        return [self._row_to_run(r) for r in rows]

    def _row_to_run(self, row: Any) -> Run:
        return Run(
            id=row["id"],
            suite_id=row["suite_id"],
            server_command=json.loads(row["server_command"]),
            model=row["model"],
            system_prompt=row["system_prompt"],
            started_at=_str_to_dt(row["started_at"]),  # type: ignore[arg-type]
            finished_at=_str_to_dt(row["finished_at"]),
            status=row["status"],
            input_tokens=row["input_tokens"],
            output_tokens=row["output_tokens"],
            stop_reason=row["stop_reason"],
        )

    # ------------------------------------------------------------------
    # Trace events
    # ------------------------------------------------------------------

    def append_event(self, event: TraceEvent) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO trace_events
                    (id, run_id, seq, event_type, timestamp, duration_ms,
                     payload, input_tokens, output_tokens)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.run_id,
                    event.seq,
                    event.event_type,
                    _dt_to_str(event.timestamp),
                    event.duration_ms,
                    json.dumps(event.payload),
                    event.input_tokens,
                    event.output_tokens,
                ),
            )

    def get_events(self, run_id: str) -> list[TraceEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM trace_events WHERE run_id=? ORDER BY seq", (run_id,)
            ).fetchall()
        return [
            TraceEvent(
                id=r["id"],
                run_id=r["run_id"],
                seq=r["seq"],
                event_type=r["event_type"],
                timestamp=_str_to_dt(r["timestamp"]),  # type: ignore[arg-type]
                duration_ms=r["duration_ms"],
                payload=json.loads(r["payload"]),
                input_tokens=r["input_tokens"],
                output_tokens=r["output_tokens"],
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Scores
    # ------------------------------------------------------------------

    def upsert_score(self, score: Score) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO scores (id, run_id, task_id, passed, score, reasoning, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    passed=excluded.passed,
                    score=excluded.score,
                    reasoning=excluded.reasoning
                """,
                (
                    score.id,
                    score.run_id,
                    score.task_id,
                    int(score.passed),
                    score.score,
                    score.reasoning,
                    _dt_to_str(score.created_at),
                ),
            )

    def get_scores(self, run_id: str) -> list[Score]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scores WHERE run_id=? ORDER BY created_at", (run_id,)
            ).fetchall()
        return [
            Score(
                id=r["id"],
                run_id=r["run_id"],
                task_id=r["task_id"],
                passed=bool(r["passed"]),
                score=r["score"],
                reasoning=r["reasoning"],
                created_at=_str_to_dt(r["created_at"]),  # type: ignore[arg-type]
            )
            for r in rows
        ]
