"""LLM-as-judge module: scores a task transcript against a rubric using Claude."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import anthropic

from mcp_bench.config import get_config

if TYPE_CHECKING:
    from mcp_bench.agent import Transcript
    from mcp_bench.suite import Task

try:
    from typing import TypedDict
except ImportError:
    from typing_extensions import TypedDict  # type: ignore[assignment]


class JudgeResult(TypedDict):
    passed: bool
    score: int      # 1-5
    reasoning: str


# Position-bias note: the judge prompt explicitly reminds the model NOT to
# favour tool calls that appear earlier in the transcript — a known LLM-as-judge
# failure mode where models treat recency/primacy as a quality signal.
#
# Score-inflation note: the prompt anchors the scale so that 3 is "acceptable /
# task completed with minor issues" and 5 is "exemplary". Without this anchor
# Claude tends to default to 4–5, compressing the useful signal range.
_JUDGE_SYSTEM_PROMPT: str = """\
You are an impartial evaluator of AI agent behavior. Your job is to judge whether \
an agent completed a task correctly by comparing its transcript against a rubric.

Scoring guidelines (1–5 integer):
  5 — Exemplary: task completed fully, efficiently, with no unnecessary steps.
  4 — Good: task completed correctly with minor inefficiencies or small gaps.
  3 — Acceptable: task mostly completed; minor issues that don't affect correctness.
  2 — Poor: task attempted but with significant errors or missing key steps.
  1 — Failure: task not completed or the agent did something clearly wrong.

Do NOT default to 5. Use the full scale. A score of 3 means the agent did its job.

Important: do NOT let the ORDER of tool calls bias your verdict. An agent that \
calls the right tool last is not worse than one that calls it first.

Call the submit_score tool with your verdict. Be concise in reasoning (1–3 sentences).\
"""

_SUBMIT_SCORE_TOOL: dict[str, Any] = {
    "name": "submit_score",
    "description": "Submit the evaluation score for the agent transcript.",
    "input_schema": {
        "type": "object",
        "properties": {
            "passed": {
                "type": "boolean",
                "description": "True if the agent completed the task satisfactorily (score >= 3).",
            },
            "score": {
                "type": "integer",
                "minimum": 1,
                "maximum": 5,
                "description": "Overall quality score from 1 (failure) to 5 (exemplary).",
            },
            "reasoning": {
                "type": "string",
                "description": "Brief explanation (1–3 sentences) for the score.",
            },
        },
        "required": ["passed", "score", "reasoning"],
    },
}

_FALLBACK: JudgeResult = {
    "passed": False,
    "score": 1,
    "reasoning": "judge did not return structured output",
}


def _format_transcript(transcript: Transcript) -> str:
    """Serialise a Transcript's messages into a human-readable plain-text string.

    Handles string content, text blocks, tool_use blocks, and tool_result blocks.

    # TODO: truncate transcript if > ~8000 chars (M9 polish)
    """
    lines: list[str] = []
    for msg in transcript.messages:
        role = msg.get("role", "unknown").upper()
        content = msg.get("content", "")

        if isinstance(content, str):
            lines.append(f"[{role}]: {content}")
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type", "")
                if btype == "text":
                    lines.append(f"[{role}]: {block.get('text', '')}")
                elif btype == "tool_use":
                    name = block.get("name", "")
                    args = block.get("input", {})
                    args_str = json.dumps(args, separators=(",", ":"))
                    lines.append(f"[{role} → TOOL_USE] {name}({args_str})")
                elif btype == "tool_result":
                    tool_id = block.get("tool_use_id", "")
                    result_content = block.get("content", "")
                    lines.append(f"[{role} → TOOL_RESULT id={tool_id}]: {result_content}")
        else:
            lines.append(f"[{role}]: {content!r}")

    return "\n".join(lines)


def judge_task(
    task: Task,
    transcript: Transcript,
    *,
    model: str = "claude-haiku-4-5-20251001",
) -> JudgeResult:
    """Call Claude to evaluate *transcript* against *task.rubric*.

    Uses tool-use with ``tool_choice={"type": "any"}`` to guarantee structured
    output without regex parsing.

    Temperature is intentionally 0 for reproducibility. Note: even at temperature 0
    the judge can vary slightly across model versions — this is a known LLM-as-judge
    limitation and does not indicate a bug.
    """
    client = anthropic.Anthropic(api_key=get_config().anthropic_api_key)

    transcript_text = _format_transcript(transcript)

    user_message = (
        f"## Task prompt\n{task.prompt}\n\n"
        f"## Rubric\n{task.rubric}\n\n"
        f"## Agent transcript\n{transcript_text}"
    )

    response = client.messages.create(
        model=model,
        max_tokens=512,
        # Temperature 0 for deterministic/reproducible scoring.
        temperature=0,
        system=_JUDGE_SYSTEM_PROMPT,
        tools=[_SUBMIT_SCORE_TOOL],
        # "any" forces Claude to call at least one tool, guaranteeing structured
        # output. We do NOT use {"type": "tool", "name": "submit_score"} as that
        # form is deprecated in newer SDK versions.
        tool_choice={"type": "any"},
        messages=[{"role": "user", "content": user_message}],
    )

    for block in response.content:
        if block.type == "tool_use" and block.name == "submit_score":
            inp = block.input
            return JudgeResult(
                passed=bool(inp["passed"]),
                score=int(inp["score"]),
                reasoning=str(inp["reasoning"]),
            )

    # Defensive fallback — should be unreachable with tool_choice="any"
    return _FALLBACK.copy()
