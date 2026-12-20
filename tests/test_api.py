"""Tests for the FastAPI backend (no live MCP/LLM calls)."""

from __future__ import annotations

import datetime
import uuid

import pytest
from fastapi.testclient import TestClient

from mcp_bench.api import app, init_store
from mcp_bench.models import Run, Score, Suite
from mcp_bench.store import Store


@pytest.fixture()
def client(tmp_path):
    db = tmp_path / "test.db"
    init_store(db)
    # startup event calls migrate()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def store(tmp_path):
    db = tmp_path / "test.db"
    s = Store(db)
    s.migrate()
    return s


@pytest.fixture()
def seeded_client(tmp_path):
    """Client with the same DB as the store fixture so we can seed directly."""
    db = tmp_path / "test.db"
    init_store(db)
    store = Store(db)
    with TestClient(app) as c:
        yield c, store


# ---------------------------------------------------------------------------
# Empty DB baseline
# ---------------------------------------------------------------------------


def test_list_suites_empty(client):
    resp = client.get("/suites")
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_runs_empty(client):
    resp = client.get("/runs")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_run_not_found(client):
    resp = client.get(f"/runs/{uuid.uuid4()}")
    assert resp.status_code == 404


def test_get_job_not_found(client):
    resp = client.get(f"/jobs/{uuid.uuid4()}")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Runs with seeded data
# ---------------------------------------------------------------------------


def test_list_runs_with_data(seeded_client):
    c, store = seeded_client
    run = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    store.create_run(run)

    resp = c.get("/runs")
    assert resp.status_code == 200
    runs = resp.json()
    assert len(runs) == 1
    assert runs[0]["id"] == run.id
    assert runs[0]["model"] == "claude-haiku-4-5-20251001"


def test_get_run_scores_empty(seeded_client):
    c, store = seeded_client
    run = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    store.create_run(run)

    resp = c.get(f"/runs/{run.id}/scores")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_run_traces_empty(seeded_client):
    c, store = seeded_client
    run = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    store.create_run(run)

    resp = c.get(f"/runs/{run.id}/traces")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_run_traces_404_for_missing_run(client):
    resp = client.get(f"/runs/{uuid.uuid4()}/traces")
    assert resp.status_code == 404


def test_get_run_scores_404_for_missing_run(client):
    resp = client.get(f"/runs/{uuid.uuid4()}/scores")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Compare endpoint
# ---------------------------------------------------------------------------


def test_compare_missing_run(seeded_client):
    c, store = seeded_client
    run = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    store.create_run(run)

    resp = c.get(f"/compare?run_a={run.id}&run_b={uuid.uuid4()}")
    assert resp.status_code == 404


def test_compare_ok(seeded_client):
    c, store = seeded_client

    run_a = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    run_b = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    store.create_run(run_a)
    store.create_run(run_b)

    score_a = Score(run_id=run_a.id, task_id="task-1", passed=True, score=4, reasoning="good")
    score_b = Score(run_id=run_b.id, task_id="task-1", passed=False, score=2, reasoning="bad")
    store.upsert_score(score_a)
    store.upsert_score(score_b)

    resp = c.get(f"/compare?run_a={run_a.id}&run_b={run_b.id}")
    assert resp.status_code == 200

    data = resp.json()
    assert data["run_a"]["id"] == run_a.id
    assert data["run_b"]["id"] == run_b.id
    assert len(data["scores_a"]) == 1
    assert len(data["scores_b"]) == 1

    diff = data["diff"]
    assert "task-1" in diff
    assert diff["task-1"]["a"]["score"] == 4
    assert diff["task-1"]["b"]["score"] == 2


def test_compare_empty_scores(seeded_client):
    c, store = seeded_client
    run_a = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    run_b = Run(server_command=["python", "toy.py"], model="claude-haiku-4-5-20251001")
    store.create_run(run_a)
    store.create_run(run_b)

    resp = c.get(f"/compare?run_a={run_a.id}&run_b={run_b.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["diff"] == {}


# ---------------------------------------------------------------------------
# Suite listing
# ---------------------------------------------------------------------------


def test_list_suites_with_data(seeded_client):
    c, store = seeded_client
    suite = Suite(name="My Suite", description="test")
    store.upsert_suite(suite)

    resp = c.get("/suites")
    assert resp.status_code == 200
    suites = resp.json()
    assert len(suites) == 1
    assert suites[0]["name"] == "My Suite"
