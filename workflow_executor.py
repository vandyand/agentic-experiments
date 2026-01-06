import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from executor import execute, ExecutionResult


ROOT = Path(__file__).resolve().parent


@dataclass
class WorkflowStepResult:
    step_id: str
    capability_id: str
    execution: ExecutionResult


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def run_workflow(spec_path: Path) -> List[WorkflowStepResult]:
    spec = _load_json(spec_path)
    steps = spec.get("steps", [])

    results: List[WorkflowStepResult] = []

    for step in steps:
        step_id = step.get("step_id", "")
        capability_id = step.get("capability_id")
        input_data = step.get("input", {}) or {}

        if not capability_id:
            raise ValueError(f"Workflow step {step_id!r} is missing capability_id")

        print(f"Running step {step_id!r} with capability {capability_id!r}...")
        execution_result = execute(capability_id, input_data)

        results.append(
            WorkflowStepResult(
                step_id=step_id,
                capability_id=capability_id,
                execution=execution_result,
            )
        )

    return results


if __name__ == "__main__":
    wf_path = ROOT / "workflows" / "autobill_workflow.json"
    if not wf_path.is_file():
        raise SystemExit(f"Missing workflow spec: {wf_path}")

    run_results = run_workflow(wf_path)

    print("\nWorkflow execution trace:")
    trace = []
    for r in run_results:
        trace.append(
            {
                "step_id": r.step_id,
                "capability_id": r.capability_id,
                "input": r.execution.input,
                "output": r.execution.output,
                "effects": r.execution.effects,
            }
        )
    print(json.dumps(trace, indent=2))

