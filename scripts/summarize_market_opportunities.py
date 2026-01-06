from __future__ import annotations

"""Summarize analyzed market opportunities into a human-readable portfolio view.

Reads `runs/market_opportunities_analyzed.jsonl` and prints:
- Overall stats (number of opportunities, score distribution).
- Top tool categories by distinct opportunities.
- Top tools by how many opportunities reference them.
- Top opportunities by priority score.

Usage (from repo root):

    . .venv/bin/activate
    python -m scripts.summarize_market_opportunities \
      --min-score 0.7 \
      --top-opportunities 10 \
      --top-tools 15
"""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ANALYZED_PATH = ROOT / "runs" / "market_opportunities_analyzed.jsonl"


def _iter_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


@dataclass
class ToolAggregate:
    id: str
    summary: str
    category: str
    opportunity_count: int = 0
    must_have_count: int = 0
    total_complexity: int = 0
    samples: int = 0

    def avg_complexity(self) -> float:
        if self.samples == 0:
            return 0.0
        return float(self.total_complexity) / float(self.samples)


def summarize(
    analyzed_path: Path,
    min_score: float,
    top_opportunities: int,
    top_tools: int,
) -> None:
    records = _iter_jsonl(analyzed_path)
    if not records:
        print(f"No analyzed opportunities found at {analyzed_path}")
        return

    # Filter by score threshold
    filtered: List[Dict[str, Any]] = []
    for rec in records:
        try:
            score = float(rec.get("priority_score", 0.0))
        except (TypeError, ValueError):
            score = 0.0
        if score >= min_score:
            filtered.append(rec)

    if not filtered:
        print(f"No opportunities with priority_score >= {min_score} in {analyzed_path}")
        return

    # Overall stats
    scores = [float(r.get("priority_score", 0.0)) for r in filtered]
    total = len(filtered)
    avg_score = sum(scores) / max(total, 1)
    max_score = max(scores)
    min_score_obs = min(scores)

    print("\n=== Market Opportunity Portfolio Summary ===")
    print(f"Source file              : {analyzed_path}")
    print(f"Total analyzed (all)     : {len(records)}")
    print(f"Filtered by score >= {min_score:.2f}: {total}")
    print(f"Score range (filtered)   : {min_score_obs:.2f} – {max_score:.2f}")
    print(f"Average score (filtered) : {avg_score:.2f}")

    # Aggregate tools
    category_to_opps: Dict[str, set] = defaultdict(set)
    tool_map: Dict[str, ToolAggregate] = {}

    for rec in filtered:
        opp_id = str(rec.get("opportunity_id") or "").strip()
        tools = rec.get("tools") or []
        # Track per-opportunity so we don't double-count tool ids within one opp
        seen_tool_ids: set[str] = set()

        for t in tools:
            if not isinstance(t, dict):
                continue

            tid = str(t.get("id") or "").strip()
            if not tid:
                continue
            if tid in seen_tool_ids:
                continue
            seen_tool_ids.add(tid)

            cat = str(t.get("category") or "other").strip()
            summary = str(t.get("summary") or "").strip()
            try:
                complexity = int(t.get("complexity") or 0)
            except (TypeError, ValueError):
                complexity = 0
            must_have = bool(t.get("must_have", True))

            if tid not in tool_map:
                tool_map[tid] = ToolAggregate(
                    id=tid,
                    summary=summary,
                    category=cat,
                    opportunity_count=0,
                    must_have_count=0,
                    total_complexity=0,
                    samples=0,
                )

            agg = tool_map[tid]
            agg.opportunity_count += 1
            if must_have:
                agg.must_have_count += 1
            if complexity > 0:
                agg.total_complexity += complexity
                agg.samples += 1

            category_to_opps[cat].add(opp_id)

    # Top categories by distinct opportunities
    print("\n--- Top Tool Categories (by distinct opportunities) ---")
    cat_counts: List[Tuple[str, int]] = sorted(
        ((cat, len(opps)) for cat, opps in category_to_opps.items()),
        key=lambda x: x[1],
        reverse=True,
    )
    if not cat_counts:
        print("No tool data available yet (tools lists may still be empty).")
    else:
        for cat, count in cat_counts:
            print(f"- {cat:20s} : {count} opportunities")

    # Top tools by number of opportunities referencing them
    print("\n--- Top Tools (by # of opportunities referencing them) ---")
    if not tool_map:
        print("No tool data available yet (tools lists may still be empty).")
    else:
        tools_sorted = sorted(
            tool_map.values(),
            key=lambda t: (t.opportunity_count, t.must_have_count, -t.avg_complexity()),
            reverse=True,
        )
        for i, t in enumerate(tools_sorted[:top_tools], start=1):
            print(
                f"{i:2d}. {t.id} "
                f"[cat={t.category}, opps={t.opportunity_count}, must_have={t.must_have_count}, "
                f"avg_complexity={t.avg_complexity():.1f}]"
            )
            if t.summary:
                print(f"    {t.summary}")

    # Top opportunities by priority score
    print("\n--- Top Opportunities (by priority_score) ---")
    top_opps = sorted(
        filtered,
        key=lambda r: float(r.get("priority_score", 0.0) or 0.0),
        reverse=True,
    )[:top_opportunities]
    for i, rec in enumerate(top_opps, start=1):
        oid = str(rec.get("opportunity_id") or "").strip()
        score = float(rec.get("priority_score", 0.0) or 0.0)
        summary = str(rec.get("summary") or "").strip()
        print(f"{i:2d}. {oid}  score={score:.2f}")
        print(f"    {summary}")

    print("\n=== End of Portfolio Summary ===\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Summarize analyzed market opportunities into a portfolio view."
    )
    parser.add_argument(
        "--file",
        type=str,
        default=str(DEFAULT_ANALYZED_PATH),
        help="Path to market_opportunities_analyzed.jsonl (default: runs/market_opportunities_analyzed.jsonl).",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=0.7,
        help="Minimum priority_score to include in the summary (default: 0.7).",
    )
    parser.add_argument(
        "--top-opportunities",
        type=int,
        default=10,
        help="Number of top opportunities to list (default: 10).",
    )
    parser.add_argument(
        "--top-tools",
        type=int,
        default=15,
        help="Number of top tools to list (default: 15).",
    )
    args = parser.parse_args()

    analyze_path = Path(args.file)
    summarize(analyzed_path=analyze_path, min_score=args.min_score, top_opportunities=args.top_opportunities, top_tools=args.top_tools)


if __name__ == "__main__":
    main()

