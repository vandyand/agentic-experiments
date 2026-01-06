"""Lite, hydrator-friendly task spec for LLM I/O.

`TaskSpecLite` is a rigid, JSON-schema-friendly representation used as
the response_format for Task Schemaons. It is converted into the richer
runtime `TaskSpec` used elsewhere in the pythonic layer.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import json
from typing import Any, Dict, List

from .. import ROOT
from .tasks import TaskSpec, VerificationOracle


TASK_SPEC_LITE_SCHEMA_PATH = ROOT / "schemas" / "biomimicry" / "pythonic_task_spec_lite.schema.json"


def load_task_spec_lite_schema() -> Dict[str, Any]:
    """Load the canonical TaskSpecLite JSON Schema from disk."""

    with TASK_SPEC_LITE_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


@dataclass
class TaskSpecLite:
    """Strict, LLM-facing task specification for JSON-schema hydration."""

    task_id: str
    description: str
    problem_type: str
    input_type: str
    input_min_length: int
    input_max_length: int
    input_min_value: int
    input_max_value: int
    input_max_str_len: int
    input_min_rows: int
    input_max_rows: int
    input_min_cols: int
    input_max_cols: int
    output_type: str
    python_lambda_oracle: str
    examples: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TaskSpecLite":
        return cls(
            task_id=str(data.get("task_id", "")),
            description=str(data.get("description", "")),
            problem_type=str(data.get("problem_type", "")),
            input_type=str(data.get("input_type", "")),
            input_min_length=int(data.get("input_min_length", 0)),
            input_max_length=int(data.get("input_max_length", 0)),
            input_min_value=int(data.get("input_min_value", 0)),
            input_max_value=int(data.get("input_max_value", 0)),
            input_max_str_len=int(data.get("input_max_str_len", 0)),
            input_min_rows=int(data.get("input_min_rows", 1)),
            input_max_rows=int(data.get("input_max_rows", 1)),
            input_min_cols=int(data.get("input_min_cols", 1)),
            input_max_cols=int(data.get("input_max_cols", 1)),
            output_type=str(data.get("output_type", "")),
            python_lambda_oracle=str(data.get("python_lambda_oracle", "")),
            examples=list(data.get("examples") or []),
        )

    def to_task_spec(self) -> TaskSpec:
        """Convert Lite spec into the richer TaskSpec used internally."""

        input_shape: Dict[str, Any] = {}
        if self.input_type == "list_int":
            input_shape = {
                "type": "List[int]",
                "min_size": self.input_min_length,
                "max_size": self.input_max_length,
                "min_value": self.input_min_value,
                "max_value": self.input_max_value,
            }
        elif self.input_type == "list_str":
            input_shape = {
                "type": "List[str]",
                "min_size": self.input_min_length,
                "max_size": self.input_max_length,
                "max_str_len": self.input_max_str_len,
            }
        elif self.input_type == "string":
            input_shape = {
                "type": "str",
                "max_str_len": self.input_max_str_len,
            }
        elif self.input_type == "int":
            input_shape = {
                "type": "int",
                "min_value": self.input_min_value,
                "max_value": self.input_max_value,
            }
        elif self.input_type == "matrix_int":
            input_shape = {
                "type": "matrix[int]",
                "min_rows": self.input_min_rows,
                "max_rows": self.input_max_rows,
                "min_cols": self.input_min_cols,
                "max_cols": self.input_max_cols,
                "min_value": self.input_min_value,
                "max_value": self.input_max_value,
            }
        else:
            # Fallback: treat as list_int with conservative defaults.
            input_shape = {
                "type": "List[int]",
                "min_size": max(0, self.input_min_length),
                "max_size": max(self.input_min_length, self.input_max_length or 10),
                "min_value": self.input_min_value,
                "max_value": self.input_max_value or 10,
            }

        if self.output_type == "list_int":
            output_shape: Dict[str, Any] = {"type": "List[int]"}
        elif self.output_type == "list_str":
            output_shape = {"type": "List[str]"}
        elif self.output_type == "string":
            output_shape = {"type": "str"}
        elif self.output_type == "int":
            output_shape = {"type": "int"}
        elif self.output_type == "matrix_int":
            output_shape = {"type": "matrix[int]"}
        elif self.output_type == "bool":
            output_shape = {"type": "bool"}
        else:
            output_shape = {"type": "List[int]"}

        oracle = VerificationOracle(
            type="python_lambda",
            python_lambda=self.python_lambda_oracle,
        )

        return TaskSpec(
            task_id=self.task_id,
            description=self.description,
            input_shape=input_shape,
            output_shape=output_shape,
            verification_oracle=oracle,
            examples=self.examples,
        )


__all__ = ["TaskSpecLite", "load_task_spec_lite_schema", "TASK_SPEC_LITE_SCHEMA_PATH"]

