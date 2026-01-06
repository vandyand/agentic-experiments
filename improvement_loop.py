import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from history_analysis import compute_capability_stats, rank_capabilities_by_performance
from evaluation import suggest_capability_improvements
from rnd_capability_bridge import integrate_rnd_with_capability_growth


ROOT = Path(__file__).resolve().parent


def run_improvement_cycle() -> Dict[str, Any]:
    """Run a single automated improvement cycle.

    For now this is read-only: it inspects history, computes stats and
    suggestions, and writes a snapshot under runs/improvement_cycles.jsonl.
    In later iterations this can be extended to:
    - down-rank underperforming capabilities for planning
    - trigger capability_growth for missing or weak areas
    """
    stats = compute_capability_stats()
    ranked = rank_capabilities_by_performance(stats)
    suggestions = suggest_capability_improvements()

    snapshot = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "ranked_stats": [
            {
                "capability_id": s.capability_id,
                "executions": s.executions,
                "evals": s.evals,
                "technical_successes": s.technical_successes,
                "avg_business_score": s.avg_business_score,
            }
            for s in ranked
        ],
        "suggestions": suggestions,
    }

    out_path = ROOT / "runs" / "improvement_cycles.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snapshot) + "\n")

    # Phase 12.5: feed recent R&D opportunities into capability growth.
    bridge_summary = integrate_rnd_with_capability_growth()
    snapshot["rnd_capability_bridge"] = bridge_summary

    return snapshot


if __name__ == "__main__":
    result = run_improvement_cycle()
    print(json.dumps(result, indent=2))

