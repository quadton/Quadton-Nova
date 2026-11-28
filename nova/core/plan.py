"""Plan structure and tolerant parsing of the planner's reply. Standard library only."""

from __future__ import annotations

import json
from dataclasses import dataclass

MAX_PLAN_STEPS = 10
MAX_STEP_CHARS = 200


@dataclass(frozen=True, slots=True)
class Plan:
    needs_tools: bool
    steps: tuple[str, ...] = ()
    answer: str | None = None


def parse_plan(text: str) -> Plan | None:
    """Parse the planner's JSON reply. Returns None if it is unusable.

    Accepts JSON wrapped in prose or code fences. The model's output is untrusted input, so
    every field is type-checked and the step list is bounded.
    """
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None

    needs_tools = data.get("needs_tools")
    raw_steps = data.get("plan", [])
    answer = data.get("answer")
    if not isinstance(needs_tools, bool):
        return None
    if not isinstance(raw_steps, list) or not all(isinstance(s, str) for s in raw_steps):
        return None
    if answer is not None and not isinstance(answer, str):
        return None

    steps = tuple(s.strip()[:MAX_STEP_CHARS] for s in raw_steps[:MAX_PLAN_STEPS] if s.strip())
    return Plan(needs_tools, steps, answer.strip() if answer and answer.strip() else None)
