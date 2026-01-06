"""SchemaonEcosystem log analysis (Phase 5 advanced logging).

This script reads `runs/schemaons/ecosystem.jsonl` and prints:

- Generations with number of Schemaons and tasks.
- Average fitness per generation.
- Tasks that acted as "stepping stones" (non-trivial learning progress).

It's intentionally lightweight and text-based so it can be run from the CLI:

    python -m biomimicry.demos.schemaon_ecosystem_analysis
"""

from __future__ import annotations

import json
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List

from biomimicry import ROOT
from biomimicry.schemaon_ecosystem import ECOSYSTEM_LOG_PATH


def _load_records(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"No ecosystem log found at {path!s}. Run the ecosystem demo/evolution first.")

    records: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            # Only keep generation records that contain a fitness_matrix.
            if "fitness_matrix" in rec:
                records.append(rec)
    return records


def analyze_generations(records: List[Dict[str, Any]]) -> None:
    print("=== Generational Summary ===")
    for rec in records:
        gen = rec.get("generation")
        num_s = rec.get("num_schemaons")
        num_t = rec.get("num_tasks")
        avg_f = rec.get("avg_fitness", {})
        avg_f_value = mean(avg_f.values()) if avg_f else 0.0
        print(f"Gen {gen:>3}: schemaons={num_s:>3}, tasks={num_t:>3}, mean_schemaon_fitness={avg_f_value:.3f}")
    print()


def analyze_tasks(records: List[Dict[str, Any]]) -> None:
    print("=== Task Progress & Stepping Stones ===")
    # Aggregate per-task avg fitness and progress across generations.
    task_history: Dict[str, List[Dict[str, float]]] = {}
    for rec in records:
        gen = rec.get("generation")
        t_avg = rec.get("task_avg_fitness", {}) or {}
        t_prog = rec.get("task_progress", {}) or {}
        for tid, avg in t_avg.items():
            hist = task_history.setdefault(tid, [])
            hist.append(
                {
                    "generation": float(gen if gen is not None else 0),
                    "avg_fitness": float(avg or 0.0),
                    "progress": float(t_prog.get(tid, 0.0) or 0.0),
                }
            )

    if not task_history:
        print("(no task history recorded)")
        return

    # Identify tasks that contributed meaningfully to learning:
    # - had positive progress at least once
    # - and reached decent avg_fitness at some point.
    stepping_stones: List[str] = []
    for tid, hist in task_history.items():
        any_positive_prog = any(h["progress"] > 0.0 for h in hist)
        max_f = max(h["avg_fitness"] for h in hist) if hist else 0.0
        if any_positive_prog and max_f >= 0.5:
            stepping_stones.append(tid)

    for tid, hist in sorted(task_history.items()):
        gens = [int(h["generation"]) for h in hist]
        avg_f_seq = [h["avg_fitness"] for h in hist]
        prog_seq = [h["progress"] for h in hist]
        print(f"- Task {tid}:")
        print(f"  generations: {gens}")
        print(f"  avg_fitness: {[round(x, 3) for x in avg_f_seq]}")
        print(f"  progress:    {[round(x, 3) for x in prog_seq]}")
        print()

    if stepping_stones:
        print("Stepping-stone tasks (non-trivial progress and decent fitness):")
        for tid in stepping_stones:
            print(f"  - {tid}")
    else:
        print("No obvious stepping-stone tasks identified yet (run more generations).")


def main() -> None:
    records = _load_records(ECOSYSTEM_LOG_PATH)
    analyze_generations(records)
    analyze_tasks(records)


if __name__ == "__main__":
    main()

