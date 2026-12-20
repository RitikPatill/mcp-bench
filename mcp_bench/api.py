"""FastAPI backend for MCP Bench — exposes the SQLite store over HTTP."""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from mcp_bench.models import Run, Score, Suite, TraceEvent
from mcp_bench.store import DEFAULT_DB_PATH, Store

app = FastAPI(title="MCP Bench API", version="0.1.0")

# ---------------------------------------------------------------------------
# Module-level state (single-user local devtool — no locks needed)
# ---------------------------------------------------------------------------

_store: Store | None = None
_jobs: dict[str, "JobStatus"] = {}


def init_store(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Configure the module-level store. Must be called before first request."""
    global _store
    _store = Store(db_path)


def _get_store() -> Store:
    if _store is None:
        raise RuntimeError("Store not initialized — call init_store() first.")
    return _store


# ---------------------------------------------------------------------------
# Pydantic response schemas
# ---------------------------------------------------------------------------


class SuiteOut(BaseModel):
    id: str
    name: str
    description: str
    created_at: str


class RunOut(BaseModel):
    id: str
    suite_id: str | None
    server_command: list[str]
    model: str
    system_prompt: str | None
    started_at: str
    finished_at: str | None
    status: str
    input_tokens: int
    output_tokens: int
    stop_reason: str


class TraceEventOut(BaseModel):
    id: str
    run_id: str
    seq: int
    event_type: str
    timestamp: str
    duration_ms: float | None
    payload: dict[str, Any]
    input_tokens: int
    output_tokens: int


class ScoreOut(BaseModel):
    id: str
    run_id: str
    task_id: str | None
    passed: bool
    score: int
    reasoning: str
    created_at: str


class JobStatus(BaseModel):
    job_id: str
    suite_name: str
    task_count: int
    status: str  # "running" | "done" | "error"
    run_ids: list[str]
    error: str | None = None


class RunRequest(BaseModel):
    suite_path: str
    server_command: list[str]
    model: str = "claude-haiku-4-5-20251001"
    system_prompt: str | None = None


class CompareOut(BaseModel):
    run_a: RunOut
    run_b: RunOut
    scores_a: list[ScoreOut]
    scores_b: list[ScoreOut]
    diff: dict[str, dict]  # task_id → {a: ScoreOut|None, b: ScoreOut|None}


# ---------------------------------------------------------------------------
# Conversion helpers
# ---------------------------------------------------------------------------


def _suite_to_out(s: Suite) -> SuiteOut:
    return SuiteOut(
        id=s.id,
        name=s.name,
        description=s.description,
        created_at=s.created_at.isoformat(),
    )


def _run_to_out(r: Run) -> RunOut:
    return RunOut(
        id=r.id,
        suite_id=r.suite_id,
        server_command=r.server_command,
        model=r.model,
        system_prompt=r.system_prompt,
        started_at=r.started_at.isoformat(),
        finished_at=r.finished_at.isoformat() if r.finished_at else None,
        status=r.status,
        input_tokens=r.input_tokens,
        output_tokens=r.output_tokens,
        stop_reason=r.stop_reason,
    )


def _event_to_out(e: TraceEvent) -> TraceEventOut:
    return TraceEventOut(
        id=e.id,
        run_id=e.run_id,
        seq=e.seq,
        event_type=e.event_type,
        timestamp=e.timestamp.isoformat(),
        duration_ms=e.duration_ms,
        payload=e.payload,
        input_tokens=e.input_tokens,
        output_tokens=e.output_tokens,
    )


def _score_to_out(s: Score) -> ScoreOut:
    return ScoreOut(
        id=s.id,
        run_id=s.run_id,
        task_id=s.task_id,
        passed=s.passed,
        score=s.score,
        reasoning=s.reasoning,
        created_at=s.created_at.isoformat(),
    )


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------


@app.on_event("startup")
def _startup() -> None:
    store = _get_store()
    store.migrate()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/suites", response_model=list[SuiteOut])
def list_suites() -> list[SuiteOut]:
    return [_suite_to_out(s) for s in _get_store().list_suites()]


@app.get("/runs", response_model=list[RunOut])
def list_runs(suite_id: str | None = None) -> list[RunOut]:
    runs = _get_store().list_runs(suite_id=suite_id)
    # most-recent-first
    runs.sort(key=lambda r: r.started_at, reverse=True)
    return [_run_to_out(r) for r in runs]


@app.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str) -> RunOut:
    run = _get_store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return _run_to_out(run)


@app.get("/runs/{run_id}/traces", response_model=list[TraceEventOut])
def get_run_traces(run_id: str) -> list[TraceEventOut]:
    # Return 404 if the run doesn't exist, empty list if it exists but has no events
    run = _get_store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return [_event_to_out(e) for e in _get_store().get_events(run_id)]


@app.get("/runs/{run_id}/scores", response_model=list[ScoreOut])
def get_run_scores(run_id: str) -> list[ScoreOut]:
    run = _get_store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return [_score_to_out(s) for s in _get_store().get_scores(run_id)]


@app.post("/runs", response_model=JobStatus)
def post_run(req: RunRequest) -> JobStatus:
    from mcp_bench.suite import load_suite

    suite = load_suite(req.suite_path)
    job_id = str(uuid.uuid4())
    job = JobStatus(
        job_id=job_id,
        suite_name=suite.name,
        task_count=len(suite.tasks),
        status="running",
        run_ids=[],
    )
    _jobs[job_id] = job

    t = threading.Thread(target=_run_job, args=(job_id, req, suite), daemon=True)
    t.start()
    return job


def _run_job(job_id: str, req: RunRequest, suite: Any) -> None:
    from mcp_bench.runner import run_suite

    try:
        results = run_suite(
            suite,
            req.server_command,
            model=req.model,
            store=_get_store(),
        )
        run_ids = [r.run.id for r in results]
        _jobs[job_id] = JobStatus(
            job_id=job_id,
            suite_name=suite.name,
            task_count=len(suite.tasks),
            status="done",
            run_ids=run_ids,
        )
    except Exception as exc:
        _jobs[job_id] = JobStatus(
            job_id=job_id,
            suite_name=suite.name,
            task_count=0,
            status="error",
            run_ids=[],
            error=str(exc),
        )


@app.get("/jobs/{job_id}", response_model=JobStatus)
def get_job(job_id: str) -> JobStatus:
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/compare", response_model=CompareOut)
def compare_runs(run_a: str, run_b: str) -> CompareOut:
    store = _get_store()
    ra = store.get_run(run_a)
    rb = store.get_run(run_b)
    if ra is None or rb is None:
        raise HTTPException(status_code=404, detail="One or both runs not found")

    scores_a = store.get_scores(run_a)
    scores_b = store.get_scores(run_b)

    scores_a_out = [_score_to_out(s) for s in scores_a]
    scores_b_out = [_score_to_out(s) for s in scores_b]

    # Build diff keyed by task_id
    all_task_ids: set[str] = set()
    map_a: dict[str, ScoreOut] = {}
    map_b: dict[str, ScoreOut] = {}
    for s in scores_a_out:
        tid = s.task_id or s.id
        map_a[tid] = s
        all_task_ids.add(tid)
    for s in scores_b_out:
        tid = s.task_id or s.id
        map_b[tid] = s
        all_task_ids.add(tid)

    diff: dict[str, dict] = {}
    for tid in sorted(all_task_ids):
        a_entry = map_a.get(tid)
        b_entry = map_b.get(tid)
        diff[tid] = {
            "a": a_entry.model_dump() if a_entry else None,
            "b": b_entry.model_dump() if b_entry else None,
        }

    return CompareOut(
        run_a=_run_to_out(ra),
        run_b=_run_to_out(rb),
        scores_a=scores_a_out,
        scores_b=scores_b_out,
        diff=diff,
    )
