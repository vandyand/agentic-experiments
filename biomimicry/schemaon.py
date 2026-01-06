"""Schemaon – atomic, schema-bound reasoning primitive.

This module implements the core `Schemaon` class described in the
Schemaon pivot docs (`schemaon-info.md` / `schemaons-pivot.md`):

- Each Schemaon has:
  - `input_schema`: JSON Schema describing valid inputs.
  - `system_prompt`: deterministic, versioned system prompt.
  - `output_schema`: JSON Schema describing valid outputs.
- `process(input_data)`:
  - Validates `input_data` against `input_schema` (hard error on failure).
  - Calls the LLM in strict JSON-schema mode (via `OpenAIJSONClient`).
  - Validates the returned JSON against `output_schema` (hard error).
  - Appends `{input, output, timestamp}` to `runs/schemaons/{id}.jsonl`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict

from jsonschema import ValidationError, validate as jsonschema_validate

from . import ROOT
from .llm_backend import LLMBackendError, OpenAIJSONClient


SCHEMAON_RUNS_DIR = ROOT / "runs" / "schemaons"


@dataclass
class Schemaon:
    """Atomic, deterministic reasoning primitive with schema-bound IO."""

    id: str
    input_schema: Dict[str, Any]
    system_prompt: str
    output_schema: Dict[str, Any]

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Run one atomic Schemaon step.

        Guarantees:
        - Raises `ValidationError` if `input_data` does not satisfy `input_schema`.
        - Raises `ValidationError` if the LLM output does not satisfy `output_schema`.
        - Raises `LLMBackendError` if the LLM call fails.
        - On success, logs `{input, output, timestamp}` to `runs/schemaons/{id}.jsonl`.
        """

        # 1) Validate input.
        jsonschema_validate(instance=input_data, schema=self.input_schema)

        # 2) Call LLM in strict JSON-schema mode.
        client = OpenAIJSONClient()
        raw_output: Dict[str, Any] = client.complete_json(
            schema=self.output_schema,
            prompt=json.dumps(input_data, ensure_ascii=False),
            system_prompt=self.system_prompt,
        )

        # 3) Validate output.
        jsonschema_validate(instance=raw_output, schema=self.output_schema)

        # 4) Log input/output pair.
        SCHEMAON_RUNS_DIR.mkdir(parents=True, exist_ok=True)
        log_path = SCHEMAON_RUNS_DIR / f"{self.id}.jsonl"
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "schemaon_id": self.id,
            "input": input_data,
            "output": raw_output,
        }
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        return raw_output


__all__ = ["Schemaon", "SCHEMAON_RUNS_DIR"]

