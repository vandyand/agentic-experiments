import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable


ROOT = Path(__file__).resolve().parent


def _iter_jsonl(path: Path) -> Iterable[Dict]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _today_utc_date_str() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def remaining_outreach_budget(max_per_day: int) -> int:
    """Compute how many outreach attempts are allowed for the rest of today."""
    if max_per_day <= 0:
        return 0

    outreach_path = ROOT / "runs" / "outreach.jsonl"
    today = _today_utc_date_str()

    used = 0
    for rec in _iter_jsonl(outreach_path):
        ts = rec.get("ts")
        if not isinstance(ts, str):
            continue
        try:
            date_str = ts.split("T", 1)[0]
        except Exception:
            continue
        if date_str != today:
            continue
        status = rec.get("status")
        if status in ("dry_run", "sent"):
            used += 1

    remaining = max_per_day - used
    return remaining if remaining > 0 else 0


def is_capability_allowed(capability_id: str) -> bool:
    """Placeholder for capability-level policies.

    For now this always returns True; in future we can:
    - Deny specific high-risk capabilities by id.
    - Require manual approval flags for payment or external-integration caps.
    """
    _ = capability_id
    return True


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "today_remaining_outreach_budget": remaining_outreach_budget(max_per_day=3),
            },
            indent=2,
        )
    )

