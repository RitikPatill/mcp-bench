"""MCP Bench Streamlit dashboard."""

from __future__ import annotations

import json
import os
import time

import requests
import streamlit as st

API = os.environ.get("MCP_BENCH_API_URL", "http://localhost:8000")


def api_get(path: str, **kwargs) -> requests.Response:
    return requests.get(f"{API}{path}", timeout=10, **kwargs)


def api_post(path: str, json_body: dict) -> requests.Response:
    return requests.post(f"{API}{path}", json=json_body, timeout=60)


# ---------------------------------------------------------------------------
# App layout
# ---------------------------------------------------------------------------

st.set_page_config(page_title="MCP Bench", layout="wide")
st.title("MCP Bench")

page = st.sidebar.radio(
    "Page",
    ["Run Suite", "Run History", "Scorecard", "Trace Viewer", "Compare"],
    key="page",
)

# ---------------------------------------------------------------------------
# Page: Run Suite
# ---------------------------------------------------------------------------

if page == "Run Suite":
    st.header("Run Suite")

    suite_path = st.text_input("Suite YAML path", placeholder="/path/to/suite.yaml")
    server_cmd_str = st.text_input("Server command (space-separated)", placeholder="node server.js")
    model = st.selectbox("Model", ["claude-haiku-4-5-20251001", "claude-sonnet-4-6"])

    if st.button("Run") and suite_path and server_cmd_str:
        server_command = server_cmd_str.split()
        try:
            resp = api_post(
                "/runs",
                {
                    "suite_path": suite_path,
                    "server_command": server_command,
                    "model": model,
                },
            )
            if resp.status_code == 200:
                job = resp.json()
                st.session_state["job_id"] = job["job_id"]
                st.session_state["job_suite"] = job["suite_name"]
                st.session_state["job_task_count"] = job["task_count"]
                st.rerun()
            else:
                st.error(f"Failed to start run: {resp.text}")
        except Exception as exc:
            st.error(f"Could not reach API: {exc}")

    if st.session_state.get("job_id"):
        job_id = st.session_state["job_id"]
        with st.spinner(f"Running suite '{st.session_state.get('job_suite', '')}' …"):
            try:
                resp = api_get(f"/jobs/{job_id}")
                if resp.status_code == 200:
                    job = resp.json()
                    if job["status"] == "running":
                        time.sleep(2)
                        st.rerun()
                    elif job["status"] == "done":
                        run_ids = job["run_ids"]
                        # Count passes
                        passes = 0
                        total = 0
                        for rid in run_ids:
                            sc_resp = api_get(f"/runs/{rid}/scores")
                            if sc_resp.status_code == 200:
                                for s in sc_resp.json():
                                    total += 1
                                    if s["passed"]:
                                        passes += 1
                        st.success(f"Done! {passes}/{total} tasks passed.")
                        if run_ids:
                            st.session_state["selected_run_id"] = run_ids[-1]
                        del st.session_state["job_id"]
                        st.rerun()
                    else:
                        st.error(f"Run failed: {job.get('error', 'unknown error')}")
                        del st.session_state["job_id"]
                        st.rerun()
            except Exception as exc:
                st.error(f"Error polling job: {exc}")

# ---------------------------------------------------------------------------
# Page: Run History
# ---------------------------------------------------------------------------

elif page == "Run History":
    st.header("Run History")

    try:
        resp = api_get("/runs")
        if resp.status_code != 200:
            st.error(f"API error: {resp.text}")
        else:
            runs = resp.json()
            if not runs:
                st.info("No runs yet.")
            else:
                import pandas as pd

                rows = []
                for r in runs:
                    rows.append(
                        {
                            "run_id": r["id"][:8] + "…",
                            "full_id": r["id"],
                            "suite_id": (r.get("suite_id") or "")[:8],
                            "model": r["model"],
                            "status": r["status"],
                            "started_at": r["started_at"][:19],
                            "tokens": r["input_tokens"] + r["output_tokens"],
                        }
                    )
                df = pd.DataFrame(rows)
                display_cols = ["run_id", "suite_id", "model", "status", "started_at", "tokens"]

                event = st.dataframe(
                    df[display_cols],
                    use_container_width=True,
                    on_select="rerun",
                    selection_mode="single-row",
                )
                selected_rows = event.selection.rows if event and event.selection else []
                if selected_rows:
                    idx = selected_rows[0]
                    st.session_state["selected_run_id"] = rows[idx]["full_id"]
                    st.info(f"Selected run: {rows[idx]['full_id']}")

                col1, col2 = st.columns(2)
                with col1:
                    if st.button("View Scorecard"):
                        st.session_state["page"] = "Scorecard"
                        st.rerun()
                with col2:
                    if st.button("View Trace"):
                        st.session_state["page"] = "Trace Viewer"
                        st.rerun()
    except Exception as exc:
        st.error(f"Could not reach API: {exc}")

# ---------------------------------------------------------------------------
# Page: Scorecard
# ---------------------------------------------------------------------------

elif page == "Scorecard":
    st.header("Scorecard")

    run_id = st.session_state.get("selected_run_id") or st.text_input("Run ID")
    if not run_id:
        st.info("Select a run from Run History or enter a Run ID above.")
    else:
        try:
            run_resp = api_get(f"/runs/{run_id}")
            if run_resp.status_code == 404:
                st.error("Run not found.")
            elif run_resp.status_code != 200:
                st.error(f"API error: {run_resp.text}")
            else:
                run = run_resp.json()
                st.markdown(
                    f"**Run ID:** `{run['id']}`  |  **Model:** {run['model']}  |  "
                    f"**Status:** {run['status']}  |  **Started:** {run['started_at'][:19]}"
                )

                scores_resp = api_get(f"/runs/{run_id}/scores")
                if scores_resp.status_code != 200:
                    st.error(f"Could not fetch scores: {scores_resp.text}")
                else:
                    scores = scores_resp.json()
                    if not scores:
                        st.info("No scores recorded for this run yet.")
                    else:
                        total = len(scores)
                        passed = sum(1 for s in scores if s["passed"])
                        avg_score = sum(s["score"] for s in scores) / total if total else 0

                        m1, m2, m3 = st.columns(3)
                        m1.metric("Passed", f"{passed}/{total}")
                        m2.metric("Failed", f"{total - passed}/{total}")
                        m3.metric("Avg Score", f"{avg_score:.1f}")

                        st.markdown("---")
                        for s in scores:
                            badge = "✅" if s["passed"] else "❌"
                            stars = "⭐" * s["score"]
                            reasoning = s["reasoning"]
                            if len(reasoning) > 120:
                                reasoning = reasoning[:120] + "…"
                            st.markdown(
                                f"**{badge} Task `{s.get('task_id') or s['id'][:8]}`** {stars}  \n"
                                f"{reasoning}"
                            )
        except Exception as exc:
            st.error(f"Could not reach API: {exc}")

# ---------------------------------------------------------------------------
# Page: Trace Viewer
# ---------------------------------------------------------------------------

elif page == "Trace Viewer":
    st.header("Trace Viewer")

    run_id = st.session_state.get("selected_run_id") or st.text_input("Run ID")
    if not run_id:
        st.info("Select a run from Run History or enter a Run ID above.")
    else:
        try:
            resp = api_get(f"/runs/{run_id}/traces")
            if resp.status_code == 404:
                st.error("Run not found.")
            elif resp.status_code != 200:
                st.error(f"API error: {resp.text}")
            else:
                events = resp.json()
                if not events:
                    st.info("No trace events for this run.")
                else:
                    for ev in events:
                        event_type = ev["event_type"]
                        payload = ev.get("payload", {})
                        duration = ev.get("duration_ms")
                        dur_str = f" `{duration:.0f}ms`" if duration is not None else ""

                        if event_type == "llm_turn":
                            tok_in = ev.get("input_tokens", 0)
                            tok_out = ev.get("output_tokens", 0)
                            content = payload.get("content", "")
                            if isinstance(content, list):
                                text_parts = [
                                    b.get("text", "") for b in content
                                    if isinstance(b, dict) and b.get("type") == "text"
                                ]
                                content = " ".join(text_parts)
                            st.markdown(
                                f'<div style="background:#dbeafe;border-left:4px solid #3b82f6;'
                                f'padding:8px 12px;margin:6px 0;border-radius:4px;">'
                                f'<b>🤖 LLM Turn</b>{dur_str} '
                                f'<small>(in:{tok_in} out:{tok_out})</small><br/>'
                                f'{str(content)[:300]}</div>',
                                unsafe_allow_html=True,
                            )
                        elif event_type == "tool_use":
                            tool_name = payload.get("tool_name", payload.get("name", "unknown"))
                            args = payload.get("arguments", payload.get("input", {}))
                            args_str = json.dumps(args)[:200]
                            st.markdown(
                                f'<div style="background:#fef3c7;border-left:4px solid #f59e0b;'
                                f'padding:8px 12px;margin:6px 0;border-radius:4px;text-align:right;">'
                                f'<b>🔧 Tool Use: {tool_name}</b>{dur_str}<br/>'
                                f'<code>{args_str}</code></div>',
                                unsafe_allow_html=True,
                            )
                        elif event_type == "tool_result":
                            content = payload.get("content", "")
                            if isinstance(content, list):
                                content = str(content)
                            content_str = str(content)[:300]
                            st.markdown(
                                f'<div style="background:#d1fae5;border-left:4px solid #10b981;'
                                f'padding:8px 12px;margin:6px 0;border-radius:4px;text-align:right;">'
                                f'<b>✅ Tool Result</b>{dur_str}<br/>'
                                f'{content_str}</div>',
                                unsafe_allow_html=True,
                            )
                        else:
                            st.markdown(
                                f'<div style="background:#f3f4f6;border-left:4px solid #9ca3af;'
                                f'padding:8px 12px;margin:6px 0;border-radius:4px;">'
                                f'<b>{event_type}</b>{dur_str}</div>',
                                unsafe_allow_html=True,
                            )
        except Exception as exc:
            st.error(f"Could not reach API: {exc}")

# ---------------------------------------------------------------------------
# Page: Compare
# ---------------------------------------------------------------------------

elif page == "Compare":
    st.header("Compare Runs")

    selected = st.session_state.get("selected_run_id", "")
    col_a, col_b = st.columns(2)
    with col_a:
        run_id_a = st.text_input("Run ID A", value=selected, key="cmp_a")
    with col_b:
        run_id_b = st.text_input("Run ID B", key="cmp_b")

    if st.button("Compare") and run_id_a and run_id_b:
        try:
            resp = api_get(f"/compare?run_a={run_id_a}&run_b={run_id_b}")
            if resp.status_code == 404:
                st.error("One or both runs not found.")
            elif resp.status_code != 200:
                st.error(f"API error: {resp.text}")
            else:
                data = resp.json()
                col1, col2 = st.columns(2)

                def _run_header(col, run: dict, scores: list[dict], label: str) -> None:
                    with col:
                        st.subheader(label)
                        st.markdown(
                            f"**ID:** `{run['id'][:8]}…`  \n"
                            f"**Model:** {run['model']}  \n"
                            f"**Status:** {run['status']}  \n"
                            f"**Started:** {run['started_at'][:19]}"
                        )
                        if scores:
                            total = len(scores)
                            passed = sum(1 for s in scores if s["passed"])
                            avg = sum(s["score"] for s in scores) / total
                            st.metric("Passed", f"{passed}/{total}")
                            st.metric("Avg Score", f"{avg:.1f}")
                            for s in scores:
                                badge = "✅" if s["passed"] else "❌"
                                st.markdown(
                                    f"{badge} `{s.get('task_id') or s['id'][:8]}` "
                                    f"{'⭐' * s['score']}"
                                )
                        else:
                            st.info("No scores yet.")

                _run_header(col1, data["run_a"], data["scores_a"], "Run A")
                _run_header(col2, data["run_b"], data["scores_b"], "Run B")

                st.markdown("---")
                st.subheader("Diff")
                diff = data.get("diff", {})
                if not diff:
                    st.info("No diff data available.")
                else:
                    import pandas as pd

                    diff_rows = []
                    for task_id, entry in diff.items():
                        a = entry.get("a")
                        b = entry.get("b")
                        score_a = a["score"] if a else None
                        score_b = b["score"] if b else None
                        passed_a = "✅" if a and a["passed"] else ("❌" if a else "—")
                        passed_b = "✅" if b and b["passed"] else ("❌" if b else "—")
                        if score_a is not None and score_b is not None:
                            delta = score_b - score_a
                            delta_str = (
                                f"🟢 +{delta}" if delta > 0
                                else (f"🔴 {delta}" if delta < 0 else "⚪ 0")
                            )
                        else:
                            delta_str = "—"
                        diff_rows.append(
                            {
                                "Task": task_id,
                                "Pass A": passed_a,
                                "Score A": score_a if score_a is not None else "—",
                                "Pass B": passed_b,
                                "Score B": score_b if score_b is not None else "—",
                                "Δ": delta_str,
                            }
                        )
                    st.table(pd.DataFrame(diff_rows))
        except Exception as exc:
            st.error(f"Could not reach API: {exc}")
