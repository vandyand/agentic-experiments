import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


ROOT = Path(__file__).resolve().parent


@dataclass
class RevenueSnapshot:
    total_amount: float
    currency: str
    count: int


def _iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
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


def compute_revenue_snapshot(payments_path: Optional[Path] = None) -> RevenueSnapshot:
    if payments_path is None:
        payments_path = ROOT / "runs" / "payments.jsonl"

    total = 0.0
    count = 0
    currency = "USD"

    for rec in _iter_jsonl(payments_path):
        try:
            amount = float(rec.get("amount", 0.0))
        except (TypeError, ValueError):
            continue
        total += amount
        count += 1
        if "currency" in rec:
            currency = str(rec["currency"])

    return RevenueSnapshot(total_amount=total, currency=currency, count=count)


def snapshot_as_dict(s: RevenueSnapshot) -> Dict[str, Any]:
    return {
        "total_amount": s.total_amount,
        "currency": s.currency,
        "count": s.count,
        "ts": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    snap = compute_revenue_snapshot()
    print(json.dumps(snapshot_as_dict(snap), indent=2))

