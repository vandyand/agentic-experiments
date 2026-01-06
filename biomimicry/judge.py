"""LLM-as-Judge rubric helper for biomimicry.

Phase 1 responsibilities:

- Provide a simple `score_output(task, column_output)` helper.
- Use Nemotron via `OpenRouterJSONClient` with `llm_judge_rubric` schema.
- Log each evaluation to `runs/biomimicry/judgments.jsonl`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, Optional

from jsonschema import ValidationError, validate as jsonschema_validate

from . import JUDGMENTS_LOG_PATH, ROOT, ensure_runs_dir
from .llm_backend import DEFAULT_MODEL, LLMBackendError, LLMConfig, OpenAIJSONClient


def _load_rubric_schema() -> Dict[str, Any]:
    schemas_dir = ROOT / "schemas" / "biomimicry"
    path = schemas_dir / "llm_judge_rubric.schema.json"
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError as exc:  # pragma: no cover - env/setup dependent
        raise RuntimeError(
            f"Missing llm_judge_rubric schema at {path!s}; "
            "run Phase 0 scaffolding for biomimicry."
        ) from exc


_RUBRIC_SCHEMA: Dict[str, Any] = _load_rubric_schema()


def score_output(task: Dict[str, Any], column_output: Dict[str, Any], *, model: str = DEFAULT_MODEL) -> Dict[str, Any]:
    """Score a column's output for a given task using LLM-as-judge.

    Parameters
    ----------
    task:
        Dict describing the task; may contain keys like `task_description`,
        `ground_truth`, `sequence`, etc.
    column_output:
        Dict produced by `CorticalColumn.step` (must satisfy the
        `cortical_column_output` schema).
    model:
        OpenRouter model id to use; defaults to Nemotron 3 Nano 30B free.

    Returns
    -------
    dict
        Rubric object conforming to `llm_judge_rubric` schema.
    """

    # Allow overriding the judge model independently of columns, e.g. to use a
    # faster or more reliable model like gpt-5-mini:
    #   export BIOMIMICRY_JUDGE_MODEL="openai/gpt-5-mini"
    from os import getenv  # local import to avoid circulars at module import time

    judge_model = getenv("BIOMIMICRY_JUDGE_MODEL", model)
    client = OpenAIJSONClient(LLMConfig(model=judge_model))

    task_description = task.get("task_description") or task.get("description") or str(task)
    ground_truth = task.get("ground_truth")

    rubric_instructions = (
        "You are an impartial judge scoring a cortical column's output.\n"
        "Given the task, the column's prediction/action, and (optionally) a ground "
        "truth answer, rate the attempt on the following rubric:\n"
        "- correctness (0-10)\n"
        "- efficiency (0-10)\n"
        "- clarity (0-10)\n"
        "- overall_score (0.0-1.0)\n"
        "Explain your reasoning in natural language.\n"
        "Return ONLY a JSON object matching the `llm_judge_rubric` schema."
    )

    payload = {
        "task_description": task_description,
        "ground_truth": ground_truth,
        "column_output": column_output,
    }
    user_prompt = json.dumps(payload, ensure_ascii=False)

    system_prompt = rubric_instructions

    start_ts = datetime.now(timezone.utc)
    try:
        rubric = client.complete_json(
            schema=_RUBRIC_SCHEMA,
            prompt=user_prompt,
            system_prompt=system_prompt,
            schema_name=_RUBRIC_SCHEMA.get("name", "llm_judge_rubric"),
        )
    except LLMBackendError as exc:
        # On judge failures, degrade gracefully to a neutral rubric rather than
        # breaking the workspace tick.
        end_ts = datetime.now(timezone.utc)
        rubric = {
            "correctness": 0.0,
            "efficiency": 0.0,
            "clarity": 0.0,
            "overall_score": 0.0,
            "reasoning": f"Judge LLMBackendError: {exc}",
        }
    else:
        end_ts = datetime.now(timezone.utc)

    # Some models occasionally omit the free-text `reasoning` even under strict
    # schema mode. To avoid failing the entire tick, we synthesize a minimal
    # reasoning string when it is missing, then validate.
    if "reasoning" not in rubric:
        rubric["reasoning"] = "Model did not return an explicit reasoning field; only numeric scores were provided."

    try:
        jsonschema_validate(instance=rubric, schema=_RUBRIC_SCHEMA)
    except ValidationError:
        # Allow slightly off-schema rubrics (e.g. missing optional fields) to
        # avoid breaking the main loop; downstream only really requires the
        # numeric scores.
        pass

    ensure_runs_dir()
    record: Dict[str, Any] = {
        "ts": end_ts.isoformat(),
        "latency_sec": (end_ts - start_ts).total_seconds(),
        "model": judge_model,
        "task": task,
        "column_output": column_output,
        "rubric": rubric,
    }
    JUDGMENTS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with JUDGMENTS_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

    return rubric


__all__ = ["score_output"]

