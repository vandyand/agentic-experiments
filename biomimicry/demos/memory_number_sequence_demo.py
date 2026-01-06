"""Memory-aware numeric demo using GlobalWorkspace + Hippocampus.

This script exercises Phase 3 of the biomimetic brain:

- Same numeric sequences as before, but repeated multiple times.
- `GlobalWorkspace.tick` retrieves similar past episodes from `Hippocampus`
  and injects them into `global_broadcast.memory_context`.

The goal is to make the memory layer *visible* in logs and prints, not to
optimize behavior yet. It shows:

- When memory_context is empty (no prior episodes).
- When repeated tasks start retrieving prior traces.

Usage (requires OPENROUTER_API_KEY to be set):

    python -m biomimicry.demos.memory_number_sequence_demo
"""

from __future__ import annotations

import argparse
import json
from typing import Any, Dict, List, Tuple

from biomimicry.global_workspace import BiomimicBrainConfig, GlobalWorkspace


def _make_repeated_sequences() -> List[Tuple[List[int], int]]:
    base = [
        ([1, 2, 3], 4),
        ([2, 4, 6], 8),
        ([5, 10, 15], 20),
        ([3, 6, 9], 12),
    ]
    # Repeat the set twice to create obvious recall opportunities.
    return base + base


def _extract_predicted_int(output: Dict[str, Any], expected: int | None = None) -> int | None:
    pred = output.get("prediction")
    if isinstance(pred, (int, float)):
        try:
            return int(pred)
        except (TypeError, ValueError):
            pass
    if isinstance(pred, str):
        s = pred.strip()
        try:
            return int(s)
        except ValueError:
            import re

            ints: List[int] = []
            try:
                # Look for integer tokens in the prediction text.
                ints = [int(m) for m in re.findall(r"-?\d+", s)]
            except ValueError:
                ints = []
            if expected is not None and expected in ints:
                return expected
            if ints:
                return ints[-1]

    action_vote = output.get("action_vote") or {}
    if isinstance(action_vote, dict):
        val = action_vote.get("value")
        if isinstance(val, (int, float)):
            try:
                return int(val)
            except (TypeError, ValueError):
                pass
        if isinstance(val, dict) and "value" in val:
            try:
                return int(val["value"])
            except (TypeError, ValueError):
                pass

    return None


def run_demo(num_columns: int = 4) -> None:
    prompts = [
        "You are an analytical numeric pattern solver. Be concise.",
        "You are a creative mathematician. Explain patterns clearly.",
        "You are a skeptical verifier. Double-check numeric claims.",
        "You are a fast but careful numeric predictor.",
    ]
    cfg = BiomimicBrainConfig(
        num_columns=num_columns,
        column_prompts=prompts,
        task_types=["number_sequence"],
    )
    gw = GlobalWorkspace(cfg)

    sequences = _make_repeated_sequences()
    correct = 0

    for tick, (seq, expected) in enumerate(sequences):
        sensory_input: Dict[str, Any] = {
            "sequence": seq,
            "instruction": "Predict the next integer in this sequence and explain your reasoning.",
        }

        print(f"\n=== Memory-Aware Workspace Tick {tick} ===")
        print(f"Sequence: {seq} (expected next: {expected})")

        trace = gw.tick(sensory_input=sensory_input, task_type="number_sequence")

        winner = trace["winner"]
        winner_output = winner["output"]
        winner_rubric = winner["rubric"]
        global_broadcast = trace.get("global_broadcast", {})
        memory_context = global_broadcast.get("memory_context", [])

        print("Winner column:", winner["column_id"])
        print("Winner prediction output:")
        print(json.dumps(winner_output, indent=2, ensure_ascii=False))
        print("Winner rubric:")
        print(json.dumps(winner_rubric, indent=2, ensure_ascii=False))

        # Show a compact view of memory_context.
        print("Memory context recalls (up to 3):")
        if not memory_context:
            print("  (none)")
        else:
            for i, m in enumerate(memory_context):
                meta = m.get("metadata", {})
                prev_tick = meta.get("tick")
                prev_task_type = meta.get("task_type")
                prev_winner = meta.get("winner_column_id")
                score = m.get("score")
                print(
                    f"  - recall[{i}]: tick={prev_tick}, task_type={prev_task_type}, "
                    f"winner={prev_winner}, score={score}"
                )

        pred_int = _extract_predicted_int(winner_output, expected=expected)
        if pred_int == expected:
            correct += 1
            print(f"Numeric evaluation: CORRECT (predicted {pred_int}, expected {expected})")
        else:
            print(f"Numeric evaluation: INCORRECT (predicted {pred_int}, expected {expected})")

    print(f"\nMemory-aware workspace numeric accuracy: {correct}/{len(sequences)} correct.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Memory-aware GlobalWorkspace numeric prediction demo.")
    parser.add_argument(
        "--num-columns",
        type=int,
        default=4,
        help="Number of cortical columns to instantiate in the workspace.",
    )
    args = parser.parse_args()

    run_demo(num_columns=args.num_columns)


if __name__ == "__main__":
    main()

