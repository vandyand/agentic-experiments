from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from jsonschema import Draft7Validator

from schema_tools import hydrate_schema


ROOT = Path(__file__).resolve().parent
PLAN_SCHEMA_PATH = ROOT / "schemas" / "maptst" / "plan_schedule.json"


@dataclass
class MaptstPlanSchedule:
    """Typed wrapper around the MaptstPlanSchedule JSON object."""

    data: Dict[str, Any]

    @property
    def project_id(self) -> str:
        return str(self.data.get("project_id", ""))

    @property
    def goal(self) -> str:
        return str(self.data.get("goal", ""))

    @property
    def tasks(self) -> List[Dict[str, Any]]:
        return list(self.data.get("tasks") or [])

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.data)


_PLAN_SCHEMA: Dict[str, Any] | None = None
_PLAN_VALIDATOR: Draft7Validator | None = None


def _load_plan_schema() -> Dict[str, Any]:
    with PLAN_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def _get_plan_validator() -> Draft7Validator:
    global _PLAN_SCHEMA, _PLAN_VALIDATOR
    if _PLAN_VALIDATOR is None:
        _PLAN_SCHEMA = _load_plan_schema()
        _PLAN_VALIDATOR = Draft7Validator(_PLAN_SCHEMA)
    return _PLAN_VALIDATOR


def validate_plan_schedule(data: Dict[str, Any]) -> None:
    _get_plan_validator().validate(data)


def run_maptst(
    goal: str,
    lanes: List[str] | None = None,
) -> MaptstPlanSchedule:
    """Run MAPTST (multi-agent plan task schedule team) for a goal.

    This function uses gpt-5-nano plus the MaptstPlanSchedule schema to
    produce a structured plan-and-schedule. The prompt asks the model to
    simulate a multi-agent team:

      - A 'planner' that identifies major milestones and workstreams.
      - A 'task-decomposer' that breaks milestones into concrete tasks.
      - A 'scheduler' that assigns dependencies, priorities, and ordinal "
        "order indices (no dates or durations).

    The final output is a single strict-JSON object conforming to
    plan_schedule.json.
    """

    lanes = lanes or ["research", "implementation", "testing"]

    system_prompt = (
        "You are MAPTST, a multi-agent plan task schedule team operating over "
        "this Python codebase of agentic systems. Internally, you coordinate "
        "three roles:\n"
        "- Planner: defines major milestones and workstreams.\n"
        "- TaskDecomposer: breaks milestones into concrete tasks.\n"
        "- Scheduler: assigns dependencies, priorities, and ordinal order "
        "indices (no dates or durations).\n\n"
        "You must output exactly ONE JSON object that conforms to the "
        "MaptstPlanSchedule schema (no prose, no markdown). Use the "
        "provided lanes as workstreams and ensure tasks form a coherent, "
        "dependency-respecting execution sequence expressed only via "
        "depends_on and order_index (no days or timestamps).\n\n"
        "Tasks must be concrete, technical, and executable by an autonomous "
        "engineering stack working directly in this repository. Prefer steps "
        "such as:\n"
        "- editing or adding Python modules under this repo,\n"
        "- updating JSON schemas under schemas/,\n"
        "- wiring or mutating agents/teams (e.g., MACGT, MAAT, MAPTST),\n"
        "- running or extending existing scripts under scripts/.\n"
        "Avoid vague corporate process (stakeholder interviews, budgeting, "
        "committees, generic 'decision gates') and avoid invented job titles "
        "like 'Research Lead'—use simple owners aligned with lanes or modules "
        "(e.g., 'research', 'design', 'implementation').\n"
    )

    user_prompt = (
        f"Overall goal (for this codebase):\n{goal}\n\n"
        f"Lanes (workstreams): {', '.join(lanes)}\n"
        "Design a realistic plan with multiple tasks, clear dependencies, "
        "and sensible ordinal order_index assignments suitable for an "
        "autonomous team operating entirely within this repository. "
        "Tasks should read like actionable TODOs for this codebase, not "
        "organizational process steps. Do NOT reference days, dates, or "
        "durations.\n"
    )

    message = f"{system_prompt}\n{user_prompt}"
    raw = hydrate_schema(PLAN_SCHEMA_PATH, message)
    validate_plan_schedule(raw)
    return MaptstPlanSchedule(raw)


if __name__ == "__main__":
    example_goal = (
        "Stand up a prototype MAPTST + MACGT evaluation pipeline that can "
        "plan, generate code, and assess capabilities over a small course of "
        "algorithmic tasks."
    )
    plan = run_maptst(example_goal)
    print(json.dumps(plan.to_dict(), indent=2))

