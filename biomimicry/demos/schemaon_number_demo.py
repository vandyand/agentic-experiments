"""Schemaon numeric prediction demo.

Phase 1 demo for the Schemaon roadmap:

- Instantiates a single `Schemaon` that predicts the next integer in a
  short sequence and explains its reasoning.
- Uses vetted number input/output schemas from `schemas/biomimicry/`.
- Logs all calls under `runs/schemaons/{schemaon_id}.jsonl`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from biomimicry import ROOT
from biomimicry.schemaon import Schemaon


def _load_schema(name: str) -> Dict[str, Any]:
    schema_path = ROOT / "schemas" / "biomimicry" / name
    with schema_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _make_sequences() -> List[Tuple[List[int], int]]:
    return [
        ([1, 2, 3], 4),
        ([2, 4, 6], 8),
        ([5, 10, 15], 20),
        ([3, 6, 9], 12),
    ]


def run_demo() -> None:
    input_schema = _load_schema("schemaon_number_input.schema.json")
    output_schema = _load_schema("schemaon_number_output.schema.json")

    system_prompt = (
        "You are a numeric pattern analyst.\n"
        "Given a short integer sequence and an instruction, infer the next "
        "integer and explain your reasoning briefly.\n"
        "You MUST respond strictly as a JSON object that conforms to the "
        "SchemaonNumberOutput schema (fields: next_int, reasoning)."
    )

    schemaon = Schemaon(
        id="number_predictor",
        input_schema=input_schema,
        system_prompt=system_prompt,
        output_schema=output_schema,
    )

    sequences = _make_sequences()
    for idx, (seq, expected) in enumerate(sequences):
        input_data: Dict[str, Any] = {
            "sequence": seq,
            "instruction": "Predict the next integer in this sequence and explain briefly.",
        }
        print(f"\n=== Schemaon Tick {idx} ===")
        print(f"Sequence: {seq} (expected next: {expected})")

        output = schemaon.process(input_data)
        print("Schemaon output:")
        print(json.dumps(output, indent=2, ensure_ascii=False))


def main() -> None:
    run_demo()


if __name__ == "__main__":
    main()

