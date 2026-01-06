"""Numeric prediction demo for a single CorticalColumn.

This script exercises Phase 1 of the biomimetic brain:

- A single `CorticalColumn` driven via Nemotron + JSON schema.
- Optional LLM-as-judge scoring for each prediction.

Usage (requires OPENROUTER_API_KEY to be set):

    python -m biomimicry.demos.number_sequence_demo
"""

from __future__ import annotations

import argparse
import json
from typing import Any, Dict, List, Tuple

from biomimicry.cortical_column import CorticalColumn, CorticalColumnConfig
from biomimicry.judge import score_output


def _make_sequences() -> List[Tuple[List[int], int]]:
    """Return a small set of toy sequences and their next values."""

    return [
        ([1, 2, 3], 4),
        ([2, 4, 6], 8),
        ([5, 10, 15], 20),
        ([3, 6, 9], 12),
    ]


def run_demo(use_judge: bool = True) -> None:
    config = CorticalColumnConfig(
        column_id="number_sequence_demo",
        system_prompt=(
            "You specialize in simple numeric pattern completion tasks. "
            "Given a short integer sequence, you predict the next number and "
            "explain your reasoning."
        ),
    )
    column = CorticalColumn(config)

    sequences = _make_sequences()

    for tick, (seq, expected) in enumerate(sequences):
        sensory_input: Dict[str, Any] = {
            "sequence": seq,
            "instruction": "Predict the next integer in this sequence and explain your reasoning.",
        }
        input_state: Dict[str, Any] = {
            "unit_id": config.column_id,
            "sensory_input": sensory_input,
            "meta": {
                "tick": tick,
                "task_type": "number_sequence",
            },
        }

        print(f"\n=== Tick {tick} ===")
        print(f"Sequence: {seq} (expected next: {expected})")

        output = column.step(input_state=input_state, global_broadcast=None)
        print("Column output:")
        print(json.dumps(output, indent=2, ensure_ascii=False))

        if use_judge:
            task = {
                "task_type": "number_sequence",
                "task_description": f"Predict the next integer in the sequence {seq}.",
                "sequence": seq,
                "ground_truth": expected,
            }
            rubric = score_output(task=task, column_output=output)
            print("Judge rubric:")
            print(json.dumps(rubric, indent=2, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Single CorticalColumn numeric prediction demo.")
    parser.add_argument(
        "--no-judge",
        action="store_true",
        help="Disable LLM-as-judge scoring (column predictions only).",
    )
    args = parser.parse_args()

    run_demo(use_judge=not args.no_judge)


if __name__ == "__main__":
    main()

