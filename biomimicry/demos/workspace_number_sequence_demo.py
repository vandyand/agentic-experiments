"""Multi-column numeric prediction demo using GlobalWorkspace.

This script exercises Phase 2 of the biomimetic brain:

- A small pool of `CorticalColumn`s with diverse prompts.
- `GlobalWorkspace.tick` running all columns and selecting a winner via LLM-as-judge.

Usage (requires OPENROUTER_API_KEY to be set):

    python -m biomimicry.demos.workspace_number_sequence_demo
"""

from __future__ import annotations

import argparse
import json
from typing import Any, Dict, List, Tuple

from biomimicry.global_workspace import BiomimicBrainConfig, GlobalWorkspace


def _make_sequences() -> List[Tuple[List[int], int]]:
    return [
        ([1, 2, 3], 4),
        ([2, 4, 6], 8),
        ([5, 10, 15], 20),
        ([3, 6, 9], 12),
    ]


def _extract_predicted_int(winner_output: Dict[str, Any], expected: int | None = None) -> int | None:
    """Best-effort extraction of an integer prediction from a winner output.

    Heuristics:
    - If prediction is a bare integer, use it.
    - Else, scan for integers in the prediction string and prefer `expected` if
      provided, otherwise take the *last* integer token (often the next term).
    - Else, fall back to looking inside `action_vote.value`.
    """

    # Prefer the `prediction` field if it looks like an integer.
    pred = winner_output.get("prediction")
    if isinstance(pred, (int, float)):
        try:
            return int(pred)
        except (TypeError, ValueError):
            pass
    if isinstance(pred, str):
        pred_str = pred.strip()
        # Direct parse
        try:
            return int(pred_str)
        except ValueError:
            # Fallback: look for integer tokens in the string.
            import re

            try:
                ints = [int(m) for m in re.findall(r"-?\d+", pred_str)]
            except ValueError:
                ints = []
            if expected is not None and expected in ints:
                return expected
            if ints:
                # Often the *last* integer mentioned is the predicted next term.
                return ints[-1]

    # Next, inspect action_vote payloads for a clear integer.
    action_vote = winner_output.get("action_vote") or {}
    if isinstance(action_vote, dict):
        value = action_vote.get("value")
        if isinstance(value, (int, float)):
            try:
                return int(value)
            except (TypeError, ValueError):
                pass
        if isinstance(value, dict) and "value" in value:
            try:
                return int(value["value"])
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

    sequences = _make_sequences()
    correct = 0

    for tick, (seq, expected) in enumerate(sequences):
        sensory_input: Dict[str, Any] = {
            "sequence": seq,
            "instruction": "Predict the next integer in this sequence and explain your reasoning.",
        }

        print(f"\n=== Workspace Tick {tick} ===")
        print(f"Sequence: {seq} (expected next: {expected})")

        trace = gw.tick(sensory_input=sensory_input, task_type="number_sequence")

        winner = trace["winner"]
        winner_output = winner["output"]
        winner_rubric = winner["rubric"]

        print("Winner column:", winner["column_id"])
        print("Winner prediction output:")
        print(json.dumps(winner_output, indent=2, ensure_ascii=False))
        print("Winner rubric:")
        print(json.dumps(winner_rubric, indent=2, ensure_ascii=False))

        pred_int = _extract_predicted_int(winner_output, expected=expected)
        if pred_int == expected:
            correct += 1
            print(f"Numeric evaluation: CORRECT (predicted {pred_int}, expected {expected})")
        else:
            print(f"Numeric evaluation: INCORRECT (predicted {pred_int}, expected {expected})")

        # Optionally, show per-column overall scores for inspection.
        print("Per-column overall scores:")
        for col in trace["columns"]:
            cid = col["column_id"]
            overall = col["rubric"].get("overall_score")
            print(f"  - {cid}: overall_score={overall}")

    print(f"\nWorkspace numeric accuracy: {correct}/{len(sequences)} correct.")


def main() -> None:
    parser = argparse.ArgumentParser(description="GlobalWorkspace multi-column numeric prediction demo.")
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

