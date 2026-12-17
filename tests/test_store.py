"""Unit tests for mcp_bench.store — no API key, no subprocess, no live server."""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest

from mcp_bench.models import Run, Score, Suite, TraceEvent
from mcp_bench.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "test.db")
    s.migrate()
    return s


# ---------------------------------------------------------------------------
# Schema migration
# ---------------------------------------------------------------------------


def test_migrate_idempotent(store):
    """Calling migrate() twice must not raise."""
    store.migrate()  # second call


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


def test_create_and_get_run(store):
    run = Run(
        id=str(uuid.uuid4()),
        server_command=["python", "toy_server.py"],
        model="claude-haiku-4-5-20251001",
        started_at=datetime(2024, 1, 1, 12, 0, 0),
    )
    store.create_run(run)

    fetched = store.get_run(run.id)
    assert fetched is not None
    assert fetched.id == run.id
    assert fetched.model == "claude-haiku-4-5-20251001"
    assert fetched.server_command == ["python", "toy_server.py"]
    assert fetched.status == "running"
    assert fetched.input_tokens == 0


def test_get_run_missing_returns_none(store):
    assert store.get_run("does-not-exist") is None


def test_update_run(store):
    run = Run(
        id=str(uuid.uuid4()),
        server_command=["python", "server.py"],
        model="claude-haiku-4-5-20251001",
    )
    store.create_run(run)

    run.status = "done"
    run.input_tokens = 100
    run.output_tokens = 200
    run.finished_at = datetime(2024, 1, 1, 12, 5, 0)
    store.update_run(run)

    updated = store.get_run(run.id)
    assert updated is not None
    assert updated.status == "done"
    assert updated.input_tokens == 100
    assert updated.output_tokens == 200
    assert updated.finished_at is not None


def test_list_runs_filter_by_suite(store):
    suite_a = str(uuid.uuid4())
    suite_b = str(uuid.uuid4())

    run1 = Run(id=str(uuid.uuid4()), suite_id=suite_a,
               server_command=["s"], model="m")
    run2 = Run(id=str(uuid.uuid4()), suite_id=suite_b,
               server_command=["s"], model="m")
    run3 = Run(id=str(uuid.uuid4()), suite_id=suite_a,
               server_command=["s"], model="m")

    for r in (run1, run2, run3):
        store.create_run(r)

    suite_a_runs = store.list_runs(suite_id=suite_a)
    assert len(suite_a_runs) == 2
    assert all(r.suite_id == suite_a for r in suite_a_runs)

    all_runs = store.list_runs()
    assert len(all_runs) == 3


# ---------------------------------------------------------------------------
# Trace events
# ---------------------------------------------------------------------------


def test_append_and_get_events(store):
    run_id = str(uuid.uuid4())

    events = [
        TraceEvent(
            id=str(uuid.uuid4()),
            run_id=run_id,
            seq=i,
            event_type=["llm_turn", "tool_use", "tool_result"][i],
            payload={"index": i},
        )
        for i in range(3)
    ]

    for e in events:
        store.append_event(e)

    fetched = store.get_events(run_id)
    assert len(fetched) == 3
    # Must be ordered by seq
    assert [e.seq for e in fetched] == [0, 1, 2]
    assert [e.event_type for e in fetched] == ["llm_turn", "tool_use", "tool_result"]
    assert fetched[1].payload == {"index": 1}


def test_get_events_empty(store):
    assert store.get_events("no-such-run") == []


# ---------------------------------------------------------------------------
# Suites
# ---------------------------------------------------------------------------


def test_upsert_suite_and_get(store):
    suite = Suite(id=str(uuid.uuid4()), name="My Suite", description="desc")
    store.upsert_suite(suite)

    fetched = store.get_suite(suite.id)
    assert fetched is not None
    assert fetched.name == "My Suite"
    assert fetched.description == "desc"


def test_upsert_suite_updates(store):
    suite = Suite(id=str(uuid.uuid4()), name="Old Name")
    store.upsert_suite(suite)

    suite.name = "New Name"
    store.upsert_suite(suite)

    fetched = store.get_suite(suite.id)
    assert fetched is not None
    assert fetched.name == "New Name"


def test_list_suites(store):
    for i in range(3):
        store.upsert_suite(Suite(id=str(uuid.uuid4()), name=f"Suite {i}"))
    assert len(store.list_suites()) == 3


# ---------------------------------------------------------------------------
# Scores
# ---------------------------------------------------------------------------


def test_upsert_score(store):
    score = Score(
        id=str(uuid.uuid4()),
        run_id=str(uuid.uuid4()),
        passed=True,
        score=4,
        reasoning="Good result",
    )
    store.upsert_score(score)

    scores = store.get_scores(score.run_id)
    assert len(scores) == 1
    assert scores[0].passed is True
    assert scores[0].score == 4
    assert scores[0].reasoning == "Good result"


def test_upsert_score_updates(store):
    run_id = str(uuid.uuid4())
    score = Score(
        id=str(uuid.uuid4()),
        run_id=run_id,
        passed=False,
        score=2,
        reasoning="Initial",
    )
    store.upsert_score(score)

    score.passed = True
    score.score = 5
    score.reasoning = "Updated"
    store.upsert_score(score)

    scores = store.get_scores(run_id)
    assert len(scores) == 1
    assert scores[0].passed is True
    assert scores[0].score == 5
