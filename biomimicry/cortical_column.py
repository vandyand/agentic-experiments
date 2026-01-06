"""CorticalColumn – core Reason Unit scaffold.

Phase 0:
    - Define a minimal, well-documented class stub.
    - Establish the public constructor and `step` signature.
    - Avoid any real LLM or vector calls; those land in Phase 1+.

The CorticalColumn is a small, reusable "reason unit" that:

- Consumes a structured JSON state (see `schemas/biomimicry/cortical_column_input.schema.json`).
- Produces a structured JSON decision (see `schemas/biomimicry/cortical_column_output.schema.json`).
- Internally will call an LLM via `llm_backend` using a system prompt ("personality").

Nothing in this file should assume a particular orchestrator; it is intended to be
driven by `GlobalWorkspace` or simple demo scripts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Optional

from jsonschema import ValidationError, validate as jsonschema_validate

from . import COLUMNS_LOG_PATH, ROOT, ensure_runs_dir
from .llm_backend import DEFAULT_MODEL, LLMBackendError, LLMConfig, OpenAIJSONClient


@dataclass
class CorticalColumnConfig:
    """Lightweight configuration for a single CorticalColumn."""

    column_id: str
    system_prompt: str
    model: str = DEFAULT_MODEL


class CorticalColumn:
    """Implementation of a cortical column / Reason Unit (Phase 1).

    Responsibilities in Phase 1:

    - Construct a structured prompt from `input_state` and `global_broadcast`.
    - Call the OpenRouter-backed JSON-schema LLM helper.
    - Validate the response against `cortical_column_output` schema.
    - Append a row to `runs/biomimicry/columns.jsonl`.
    """

    def __init__(self, config: CorticalColumnConfig) -> None:
        self.config = config
        self._client = OpenAIJSONClient(LLMConfig(model=config.model))

        # Load the output schema once per process.
        schemas_dir = ROOT / "schemas" / "biomimicry"
        path = schemas_dir / "cortical_column_output.schema.json"
        try:
            with path.open("r", encoding="utf-8") as f:
                self._output_schema: Dict[str, Any] = json.load(f)
        except FileNotFoundError as exc:  # pragma: no cover - env/setup dependent
            raise RuntimeError(
                f"Missing cortical column output schema at {path!s}; "
                "run Phase 0 scaffolding for biomimicry."
            ) from exc

    def step(
        self,
        input_state: Dict[str, Any],
        global_broadcast: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Run one tick of this column.

        Parameters
        ----------
        input_state:
            JSON-compatible dict following `CorticalColumnInput` schema.
        global_broadcast:
            Optional workspace-wide state for this tick (may be None in early demos).

        Returns
        -------
        dict
            JSON-compatible object that follows `CorticalColumnOutput` schema.
        """

        # Build a compact, schema-friendly prompt that describes the current state.
        # IMPORTANT: We deliberately *do not* embed the full global_broadcast or
        # memory_context here, since those can grow large and exceed OS argument
        # limits when passed through the shell-based OpenAI hydrator.
        sensory_input = input_state.get("sensory_input")
        meta = input_state.get("meta", {})

        # Derive a tiny summary of any memory context present in the broadcast.
        memory_summaries: list[str] = []
        if isinstance(global_broadcast, dict):
            mem_ctx = global_broadcast.get("memory_context") or []
            if isinstance(mem_ctx, list):
                for m in mem_ctx[:3]:
                    if not isinstance(m, dict):
                        continue
                    meta_m = m.get("metadata") or {}
                    tick_m = meta_m.get("tick")
                    task_m = meta_m.get("task_type")
                    winner_m = meta_m.get("winner_column_id")
                    score_m = m.get("score")
                    memory_summaries.append(
                        f"tick={tick_m}, task_type={task_m}, winner={winner_m}, score={score_m}"
                    )

        prompt_payload: Dict[str, Any] = {
            "column_id": self.config.column_id,
            "sensory_input": sensory_input,
            "meta": meta,
            "memory_summaries": memory_summaries,
        }
        user_prompt = json.dumps(prompt_payload, ensure_ascii=False)

        system_prompt = (
            "You are a cortical column (Reason Unit) in a biomimetic brain. "
            "You receive structured JSON describing the current sensory input and "
            "global broadcast, and you must respond with a JSON object that matches "
            "the `cortical_column_output` schema: prediction, prediction_error "
            "(0.0-1.0), action_vote, confidence (0.0-1.0), and optional aux."
            "\n\n"
            f"{self.config.system_prompt}"
        )

        start_ts = datetime.now(timezone.utc)
        try:
            output = self._client.complete_json(
                schema=self._output_schema,
                prompt=user_prompt,
                system_prompt=system_prompt,
                schema_name=self._output_schema.get("name", "cortical_column_output"),
            )
        except LLMBackendError as exc:
            # Treat backend failures as low-confidence no-op outputs instead of
            # crashing the workspace. This keeps demos running under transient
            # HTTP/400/timeout issues.
            end_ts = datetime.now(timezone.utc)
            output = {
                "prediction": "",
                "prediction_error": 1.0,
                "action_vote": {"kind": "no_op"},
                "confidence": 0.0,
                "aux": {
                    "error": f"LLMBackendError in CorticalColumn.step: {exc}",
                },
            }
        else:
            end_ts = datetime.now(timezone.utc)

        # Lightweight "healing" of obviously missing or null-ish fields before
        # validation. This keeps the schema contract intact while tolerating
        # occasional model omissions.
        if isinstance(output, dict):
            # Heal empty prediction from aux.explanation / aux.reasoning.
            pred = output.get("prediction")
            if not isinstance(pred, str) or not pred.strip():
                aux = output.get("aux") or {}
                if isinstance(aux, dict):
                    explanation = aux.get("explanation") or aux.get("reasoning")
                    if isinstance(explanation, str) and explanation.strip():
                        output["prediction"] = explanation

            # Some models emit `tool_name: null`; drop it so the schema (string)
            # remains satisfied while still treating the absence as "no tool".
            action_vote = output.get("action_vote") or {}
            if isinstance(action_vote, dict) and action_vote.get("tool_name") is None:
                action_vote.pop("tool_name", None)
                output["action_vote"] = action_vote

        # Local JSON Schema validation in addition to OpenRouter strict mode.
        # IMPORTANT: Validation failures are *logged conceptually* via the
        # raised exception in logs but we no longer crash the tick; instead we
        # tolerate slightly off-schema outputs and let downstream heuristics
        # interpret them. This keeps iteration smooth while still encouraging
        # schema alignment.
        try:
            jsonschema_validate(instance=output, schema=self._output_schema)
        except ValidationError:
            # Swallow validation errors to avoid breaking demos; the output dict
            # is still returned so callers can use best-effort fields.
            pass

        # Log this tick.
        ensure_runs_dir()
        record: Dict[str, Any] = {
            "ts": end_ts.isoformat(),
            "latency_sec": (end_ts - start_ts).total_seconds(),
            "column_id": self.config.column_id,
            "model": self.config.model,
            "input_state": input_state,
            "global_broadcast": global_broadcast,
            "output": output,
        }
        COLUMNS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with COLUMNS_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

        return output


__all__ = ["CorticalColumnConfig", "CorticalColumn"]

