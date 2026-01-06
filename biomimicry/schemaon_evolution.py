"""MyceliumEvolution – tournament selection for Schemaons.

This module implements a first pass at the `MyceliumEvolution` helper
described in the Schemaon pivot docs (`schemaon-info.md`), operating
over a `SchemaonNetwork`:

- Evaluates each Schemaon on a set of test cases.
- Computes a scalar fitness per Schemaon.
- Spawns prompt-mutated variants from top performers.
- Optionally integrates better variants into the network.
- Logs per-generation summaries to `runs/schemaons/mycelium_evolution.jsonl`.

This is intentionally simple and can be extended later with:
- LLM-as-judge scoring for richer tasks.
- Schema mutations (input/output schemas).
- More advanced selection and culling strategies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any, Dict, List

from . import ROOT
from .schemaon_network import SchemaonNetwork
from .evolution import mutate_prompt


EVOLUTION_LOG_PATH = ROOT / "runs" / "schemaons" / "mycelium_evolution.jsonl"


def evaluate_schemaon(schemaon, test_cases: List[Dict[str, Any]]) -> float:
    """Evaluate a single Schemaon on a list of test cases.

    Current heuristic:
    - If `schemaon.process(test)` succeeds without raising, score=1.0.
    - If it raises (validation/LLM issues), score=0.0.
    - Fitness is the mean score over test cases.
    """

    if not test_cases:
        return 0.0

    scores: List[float] = []
    for test in test_cases:
        try:
            schemaon.process(test)
            scores.append(1.0)
        except Exception:
            scores.append(0.0)
    return sum(scores) / len(scores)


@dataclass
class MyceliumEvolution:
    """Natural selection for Schemaons within a SchemaonNetwork."""

    def tournament(
        self,
        network: SchemaonNetwork,
        test_cases: List[Dict[str, Any]],
        generations: int,
    ) -> None:
        """Run generations of tournament selection.

        For each generation:
        1. Evaluate all Schemaons on test_cases (fitness in [0, 1]).
        2. Select top 50% as survivors.
        3. For each survivor, spawn a prompt-mutated variant and evaluate it.
        4. If a variant outperforms its parent, add it to the network and
           optionally update the parent's fitness.
        5. Log a generation summary row to JSONL.
        """

        EVOLUTION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

        for gen in range(generations):
            # Step 1: compute fitness for each Schemaon.
            fitnesses: Dict[str, float] = {}
            for schemaon_id, schemaon in network.schemaons.items():
                fitnesses[schemaon_id] = evaluate_schemaon(schemaon, test_cases)

            if not fitnesses:
                break

            # Step 2: select top 50% survivors.
            ranked = sorted(fitnesses.items(), key=lambda kv: kv[1], reverse=True)
            cutoff = max(1, len(ranked) // 2)
            survivors = [sid for sid, _ in ranked[:cutoff]]

            # Step 3: spawn and evaluate prompt-mutated variants.
            variants_added: Dict[str, float] = {}
            for survivor_id in survivors:
                parent = network.schemaons[survivor_id]
                variant = network.spawn_variant(
                    survivor_id,
                    {"system_prompt": mutate_prompt(parent.system_prompt)},
                )
                v_fit = evaluate_schemaon(variant, test_cases)

                if v_fit > fitnesses.get(survivor_id, 0.0):
                    network.schemaons[variant.id] = variant
                    variants_added[variant.id] = v_fit

            # Step 4: log generation summary.
            gen_record = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "generation": gen,
                "num_schemaons": len(network.schemaons),
                "fitnesses": fitnesses,
                "survivors": survivors,
                "variants_added": variants_added,
            }
            with EVOLUTION_LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(json.dumps(gen_record, ensure_ascii=False) + "\n")


__all__ = ["MyceliumEvolution", "evaluate_schemaon", "EVOLUTION_LOG_PATH"]

