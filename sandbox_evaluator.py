import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from capabilities import CapabilityRegistry
from executor import ExecutionResult, execute


ROOT = Path(__file__).resolve().parent


@dataclass
class SandboxEvalResult:
    capability_id: str
    implementation_kind: str
    success: bool
    error: str | None
    output_status: str | None


def _load_registry() -> CapabilityRegistry:
    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")
    return CapabilityRegistry.from_index(cap_index)


def _example_input_for_capability(cap_id: str) -> Dict[str, Any] | None:
    """Hard-coded example inputs for sandbox tests.

    For real systems this would be schema-driven or learned from history.
    """
    if cap_id in ("send-invoice-email", "send-invoice-email-python", "send-payment-reminder-email-python"):
        return {
            "to": "sandbox@example.com",
            "invoice_id": "SBX-1",
            "subject": "Sandbox Invoice SBX-1",
        }
    return None


def run_sandbox_evals() -> List[SandboxEvalResult]:
    """Run sandbox evaluations for external capabilities and log results.

    Currently focuses on:
    - capabilities with implementation.kind == 'node_red'
    - selected email-related python_function capabilities for comparison
    """
    registry = _load_registry()
    out_path = ROOT / "runs" / "sandbox_evals.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    results: List[SandboxEvalResult] = []

    for cap in registry.all():
        if cap.implementation.kind not in ("node_red", "python_function"):
            continue

        example_input = _example_input_for_capability(cap.capability_id)
        if not example_input:
            continue

        success = False
        error: str | None = None
        output_status: str | None = None

        try:
            result: ExecutionResult = execute(cap.capability_id, example_input)
            success = True
            output_status = str(result.output.get("status"))
        except Exception as exc:  # pragma: no cover - environment / network failures, etc.
            error = str(exc)

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "capability_id": cap.capability_id,
            "implementation_kind": cap.implementation.kind,
            "input": example_input,
            "success": success,
            "error": error,
            "output_status": output_status,
        }

        with out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

        results.append(
            SandboxEvalResult(
                capability_id=cap.capability_id,
                implementation_kind=cap.implementation.kind,
                success=success,
                error=error,
                output_status=output_status,
            )
        )

    return results


if __name__ == "__main__":
    res = run_sandbox_evals()
    print(
        json.dumps(
            [
                {
                    "capability_id": r.capability_id,
                    "implementation_kind": r.implementation_kind,
                    "success": r.success,
                    "error": r.error,
                    "output_status": r.output_status,
                }
                for r in res
            ],
            indent=2,
        )
    )

