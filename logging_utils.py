import json
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).resolve().parent


def _append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def log_execution(record: Dict[str, Any]) -> None:
    """Append an execution record to runs/executions.jsonl."""
    out = ROOT / "runs" / "executions.jsonl"
    _append_jsonl(out, record)


def log_evaluation(record: Dict[str, Any]) -> None:
    """Append an evaluation record to runs/evaluations.jsonl."""
    out = ROOT / "runs" / "evaluations.jsonl"
    _append_jsonl(out, record)


def log_with_timestamp(base_record: Dict[str, Any], kind: str) -> None:
    """Helper to attach a UTC timestamp and log to the appropriate stream."""
    from datetime import datetime, timezone

    record = dict(base_record)
    record.setdefault("ts", datetime.now(timezone.utc).isoformat())

    if kind == "execution":
        log_execution(record)
    elif kind == "evaluation":
        log_evaluation(record)
    else:
        raise ValueError(f"Unknown log kind: {kind!r}")

