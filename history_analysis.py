import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


ROOT = Path(__file__).resolve().parent


@dataclass
class CapabilityStats:
    capability_id: str
    executions: int
    evals: int
    technical_successes: int
    avg_business_score: float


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
                # Skip malformed lines rather than crashing the analysis.
                continue


def compute_capability_stats(
    executions_path: Optional[Path] = None, evaluations_path: Optional[Path] = None
) -> List[CapabilityStats]:
    """Compute simple per-capability metrics from history logs."""
    if executions_path is None:
        executions_path = ROOT / "runs" / "executions.jsonl"
    if evaluations_path is None:
        evaluations_path = ROOT / "runs" / "evaluations.jsonl"

    exec_counts: Dict[str, int] = defaultdict(int)
    tech_successes: Dict[str, int] = defaultdict(int)

    for rec in _iter_jsonl(executions_path):
        cid = rec.get("capability_id")
        if not cid:
            continue
        exec_counts[cid] += 1
        output = rec.get("output") or {}
        status = output.get("status")
        if status == "success":
            tech_successes[cid] += 1

    eval_counts: Dict[str, int] = defaultdict(int)
    business_sums: Dict[str, float] = defaultdict(float)

    for rec in _iter_jsonl(evaluations_path):
        cid = rec.get("capability_id")
        if not cid:
            continue
        eval_counts[cid] += 1
        try:
            business_sums[cid] += float(rec.get("business_score", 0.0))
        except (TypeError, ValueError):
            continue

    all_cap_ids = set(exec_counts.keys()) | set(eval_counts.keys())
    stats: List[CapabilityStats] = []

    for cid in sorted(all_cap_ids):
        e = exec_counts.get(cid, 0)
        ev = eval_counts.get(cid, 0)
        ts = tech_successes.get(cid, 0)
        avg_b = (business_sums.get(cid, 0.0) / ev) if ev > 0 else 0.0
        stats.append(
            CapabilityStats(
                capability_id=cid,
                executions=e,
                evals=ev,
                technical_successes=ts,
                avg_business_score=avg_b,
            )
        )

    return stats


def rank_capabilities_by_performance(stats: List[CapabilityStats]) -> List[CapabilityStats]:
    """Return stats sorted by a simple composite performance score.

    Current heuristic: primary key avg_business_score, tie-breaker technical_success rate,
    then raw execution count.
    """

    def _score(s: CapabilityStats) -> float:
        tech_rate = (s.technical_successes / float(s.executions or 1)) if s.executions > 0 else 0.0
        return (s.avg_business_score * 0.7) + (tech_rate * 0.3)

    return sorted(
        stats,
        key=lambda s: (_score(s), s.executions),
        reverse=True,
    )


if __name__ == "__main__":
    stats = compute_capability_stats()
    ranked = rank_capabilities_by_performance(stats)
    for s in ranked:
        print(
            json.dumps(
                {
                    "capability_id": s.capability_id,
                    "executions": s.executions,
                    "evals": s.evals,
                    "technical_successes": s.technical_successes,
                    "avg_business_score": s.avg_business_score,
                }
            )
        )

