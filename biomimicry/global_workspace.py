"""GlobalWorkspace – Thalamus-style winner-take-all scaffold.

Phase 0:
    - Define the public `GlobalWorkspace` interface and config dataclasses.
    - Do **not** implement any LLM calls, gating, or memory yet.

In later phases this class will:

- Hold a pool of `CorticalColumn` instances.
- Query `Hippocampus` for relevant episodes each tick.
- Build a `global_broadcast` context.
- Run a gated subset of columns, score them via LLM-as-judge, and pick a winner.
- Log a `brain_tick_trace` row to `runs/biomimicry/workspace.jsonl`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any, Dict, List

from jsonschema import ValidationError, validate as jsonschema_validate

from . import ROOT, WORKSPACE_LOG_PATH, ensure_runs_dir
from .cortical_column import CorticalColumn, CorticalColumnConfig
from .judge import score_output
from .evolution import EvolutionStats
from .hippocampus import Hippocampus, HippocampusConfig


@dataclass
class BiomimicBrainConfig:
    """Configuration for a small cortical field managed by GlobalWorkspace."""

    num_columns: int = 1
    column_prompts: List[str] = field(default_factory=list)
    task_types: List[str] = field(default_factory=list)


class GlobalWorkspace:
    """Global Workspace / Thalamus coordinator (Phase 2).

    Responsibilities in Phase 2:

    - Maintain a pool of `CorticalColumn` instances.
    - For each tick:
      - Construct a (currently simple) `global_broadcast` context.
      - Gate which columns run for a given `task_type`.
      - Call `column.step` for each active column.
      - Score outputs via `judge.score_output`.
      - Select a winner and emit a `brain_tick_trace`-shaped dict.
      - Append the trace to `runs/biomimicry/workspace.jsonl`.
    """

    def __init__(self, config: BiomimicBrainConfig) -> None:
        self.config = config
        self._columns: List[CorticalColumn] = []
        self._tick_counter: int = 0
        self._hippocampus = Hippocampus(HippocampusConfig())
        self._evolution_stats = EvolutionStats()

        # Instantiate the requested number of columns with provided or generic prompts.
        prompts = (
            config.column_prompts
            if config.column_prompts
            else [f"You are a generic reasoning column #{i}." for i in range(config.num_columns)]
        )
        # Pad / trim to exactly num_columns.
        prompts = (prompts + prompts * (config.num_columns // max(1, len(prompts)) + 1))[
            : config.num_columns
        ]

        for idx, prompt in enumerate(prompts):
            col_cfg = CorticalColumnConfig(column_id=f"col_{idx}", system_prompt=prompt)
            self._columns.append(CorticalColumn(col_cfg))

        # Load brain tick trace schema once.
        schemas_dir = ROOT / "schemas" / "biomimicry"
        trace_schema_path = schemas_dir / "brain_tick_trace.schema.json"
        try:
            with trace_schema_path.open("r", encoding="utf-8") as f:
                self._trace_schema: Dict[str, Any] = json.load(f)
        except FileNotFoundError as exc:  # pragma: no cover - env/setup dependent
            raise RuntimeError(
                f"Missing brain tick trace schema at {trace_schema_path!s}; "
                "run Phase 0 scaffolding for biomimicry."
            ) from exc

    def _gate(self, task_type: str) -> List[int]:
        """Return indices of columns to run for this task_type.

        Phase 2 keeps this simple: all columns are active. Later phases can
        implement more selective, statistics- or embedding-based gating.
        """

        return list(range(len(self._columns)))

    def tick(self, sensory_input: Dict[str, Any], task_type: str) -> Dict[str, Any]:
        """Run a single brain tick.

        Parameters
        ----------
        sensory_input:
            Task-specific payload for this tick (shape is task dependent).
        task_type:
            High-level tag (e.g. "math", "code", "planning").

        Returns
        -------
        dict
            A `brain_tick_trace`-compatible structure describing the tick:
            winner, per-column outputs and scores, and global broadcast.
        """

        if not self._columns:
            raise RuntimeError("GlobalWorkspace has no columns configured.")

        self._tick_counter += 1
        tick_id = self._tick_counter

        # Phase 3: query hippocampus for similar past episodes to build a simple
        # memory context. This is intentionally lightweight.
        recalls = self._hippocampus.recall(
            {"sensory_input": sensory_input, "task_type": task_type},
            task_type=task_type,
            k=3,
        )
        memory_context = [
            {
                "text": r.get("text"),
                "score": r.get("score"),
                "metadata": r.get("metadata", {}),
            }
            for r in recalls
        ]

        global_broadcast: Dict[str, Any] = {
            "task_type": task_type,
            "memory_context": memory_context,
        }

        active_indices = self._gate(task_type)

        per_column: List[Dict[str, Any]] = []
        best_idx: int | None = None
        best_score: float = float("-inf")

        for idx in active_indices:
            column = self._columns[idx]
            input_state: Dict[str, Any] = {
                "unit_id": column.config.column_id,
                "sensory_input": sensory_input,
                "global_broadcast": global_broadcast,
                "meta": {
                    "tick": tick_id,
                    "task_type": task_type,
                },
            }

            start_ts = datetime.now(timezone.utc)
            output = column.step(input_state=input_state, global_broadcast=global_broadcast)
            end_ts = datetime.now(timezone.utc)

            task = {
                "task_type": task_type,
                "task_description": f"Handle task_type={task_type!r} for sensory_input={sensory_input!r}",
            }
            rubric = score_output(task=task, column_output=output)

            score = float(rubric.get("overall_score", 0.0) or 0.0)
            if score > best_score:
                best_score = score
                best_idx = idx

            per_column.append(
                {
                    "column_id": column.config.column_id,
                    "latency_sec": (end_ts - start_ts).total_seconds(),
                    "output": output,
                    "rubric": rubric,
                }
            )

        assert best_idx is not None  # we always have at least one column
        winner_column = self._columns[best_idx]
        winner_info = next(
            item for item in per_column if item["column_id"] == winner_column.config.column_id
        )

        trace: Dict[str, Any] = {
            "tick": tick_id,
            "task_type": task_type,
            "winner_column_id": winner_column.config.column_id,
            "global_broadcast": global_broadcast,
            "columns": per_column,
            "winner": {
                "column_id": winner_column.config.column_id,
                "output": winner_info["output"],
                "rubric": winner_info["rubric"],
            },
        }

        # Validate against brain_tick_trace schema (soft guardrail). We log and
        # continue on validation errors to avoid disrupting experiments.
        try:
            jsonschema_validate(instance=trace, schema=self._trace_schema)
        except ValidationError:
            pass

        # Log the tick.
        ensure_runs_dir()
        WORKSPACE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with WORKSPACE_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(trace) + "\n")

        # Store an episodic record in hippocampus capturing the winner context.
        episode_record: Dict[str, Any] = {
            "tick": tick_id,
            "task_type": task_type,
            "sensory_input": sensory_input,
            "global_broadcast": global_broadcast,
            "winner_column_id": winner_column.config.column_id,
            "winner_output": winner_info["output"],
            "winner_rubric": winner_info["rubric"],
        }
        try:
            self._hippocampus.store(episode_record)
        except Exception:
            # Hippocampus is best-effort; failures should not break the tick.
            pass

        # Update evolution/performance statistics for this tick.
        try:
            self._evolution_stats.record_tick(
                tick=tick_id,
                task_type=task_type,
                per_column=per_column,
                winner_column_id=winner_column.config.column_id,
            )
        except Exception:
            # Evolution stats are advisory; failures should not affect ticks.
            pass

        return trace


__all__ = ["BiomimicBrainConfig", "GlobalWorkspace"]

