"""Lite, JSON-schema-friendly spec for planted certifier tasks.

`PlantedCertifierSpecLite` is the LLM-facing representation for the
tester–planter engine. It encodes a planted certifier problem in a
strict, flat shape suitable for OpenAI's JSON hydrator, and is then
converted into a richer `PlantedTaskSpec` + `TaskSpec` at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import json
from typing import Any, Dict, List

from .. import ROOT
from .tasks import TaskSpec, VerificationOracle
from .planted_tasks import PlantingMeta, PlantedTaskSpec, subset_sum_oracle_lambda


PLANTED_CERTIFIER_SPEC_LITE_SCHEMA_PATH = (
    ROOT / "schemas" / "biomimicry" / "planted_certifier_spec_lite.schema.json"
)


def load_planted_certifier_spec_lite_schema() -> Dict[str, Any]:
    """Load the canonical PlantedCertifierSpecLite JSON Schema from disk."""

    with PLANTED_CERTIFIER_SPEC_LITE_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


@dataclass
class PlantedCertifierSpecLite:
    """Strict, LLM-facing planted certifier specification.

    This is intentionally flat and fully-typed to make it easy for
    strict JSON-mode hydration. It currently focuses on the
    `subset_sum` family over integer sequences.
    """

    task_id: str
    description: str
    domain: str
    family: str
    difficulty: str
    n_min: int
    n_max: int
    value_min: int
    value_max: int
    subset_size_min: int
    subset_size_max: int
    python_lambda_oracle: str
    examples: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlantedCertifierSpecLite":
        return cls(
            task_id=str(data.get("task_id", "")),
            description=str(data.get("description", "")),
            domain=str(data.get("domain", "")),
            family=str(data.get("family", "")),
            difficulty=str(data.get("difficulty", "")),
            n_min=int(data.get("n_min", 5)),
            n_max=int(data.get("n_max", 10)),
            value_min=int(data.get("value_min", 1)),
            value_max=int(data.get("value_max", 20)),
            subset_size_min=int(data.get("subset_size_min", 2)),
            subset_size_max=int(data.get("subset_size_max", 3)),
            python_lambda_oracle=str(data.get("python_lambda_oracle", "")),
            examples=list(data.get("examples") or []),
        )

    def to_planted_task_spec(self) -> PlantedTaskSpec:
        """Convert Lite spec into a PlantedTaskSpec + TaskSpec pair.

        For now we support only the `sequence` / `subset_sum` combo and
        use the planting parameters directly for PlantingMeta.
        """

        # Domain/family guards – future work could support more.
        domain = self.domain or "sequence"
        family = self.family or "subset_sum"
        if domain != "sequence" or family != "subset_sum":
            raise ValueError(
                f"Unsupported planted problem configuration: domain={domain!r}, family={family!r}"
            )

        difficulty = self.difficulty or "easy"

        # For now we keep planted subset-sum instances non-negative so that
        # the simple baseline solver used in demos can reliably find a
        # solution. This can be relaxed later once we upgrade the solver.
        value_min = max(0, self.value_min)
        value_max = max(value_min, self.value_max)

        meta = PlantingMeta(
            domain="sequence",
            family="subset_sum",
            difficulty=difficulty,  # type: ignore[arg-type]
            n_min=self.n_min,
            n_max=self.n_max,
            value_min=value_min,
            value_max=value_max,
            subset_size_min=self.subset_size_min,
            subset_size_max=self.subset_size_max,
        )

        # Public-facing TaskSpec mirrors the planted subset-sum task.
        input_shape: Dict[str, Any] = {
            "type": "subset_sum_instance",
            "structure": "dict(numbers=List[int], target=int)",
        }
        output_shape: Dict[str, Any] = {"type": "List[int]"}

        # For now we standardize on a canonical constraint-only oracle for
        # subset-sum tasks so that solver expectations are consistent and
        # we are robust to LLM drift in `python_lambda_oracle`.
        oracle = VerificationOracle(type="python_lambda", python_lambda=subset_sum_oracle_lambda())

        public_task = TaskSpec(
            task_id=self.task_id,
            description=self.description,
            input_shape=input_shape,
            output_shape=output_shape,
            verification_oracle=oracle,
            examples=self.examples,
        )

        return PlantedTaskSpec(public_task=public_task, planting_meta=meta)


__all__ = [
    "PlantedCertifierSpecLite",
    "load_planted_certifier_spec_lite_schema",
    "PLANTED_CERTIFIER_SPEC_LITE_SCHEMA_PATH",
]

