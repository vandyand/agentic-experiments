"""Pythonic ecosystem helpers and a simple evolution loop.

This module:

- Bridges Pythonic TaskSpecs with the SchemaonEcosystem.Task dataclass.
- Provides a lightweight `PythonicEcosystem` that treats Schemaons as
  solver generators and uses property-based verification as fitness.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional

from .. import ROOT
from ..schemaon import Schemaon
from ..schemaon_ecosystem import Task as EcosystemTask
from ..evolution import mutate_prompt
from .fitness import PythonicFitnessEvaluator
from .tasks import TaskSpec, is_constraint_only_oracle
from .schemaons import TaskSchemaon


def task_spec_to_ecosystem_task(spec: TaskSpec) -> EcosystemTask:
    """Convert a Pythonic TaskSpec into a SchemaonEcosystem Task.

    We store the TaskSpec's JSON representation as the `input_template`
    for the ecosystem task. This allows Schemaons to receive the full
    task specification as their input payload.
    """

    return EcosystemTask(
        id=spec.task_id,
        input_template=spec.to_dict(),
        description=spec.description,
        expected_schema=None,
    )


def ecosystem_task_to_task_spec(task: EcosystemTask) -> Optional[TaskSpec]:
    """Best-effort conversion from a SchemaonEcosystem Task back to TaskSpec.

    If `task.input_template` looks like a TaskSpec-shaped dict, we
    hydrate it; otherwise we return None.
    """

    data: Dict[str, Any] = task.input_template or {}
    if not isinstance(data, dict):
        return None

    # Heuristic: require the core TaskSpec keys to be present.
    required_keys = {"task_id", "description", "input_shape", "output_shape", "verification_oracle"}
    if not required_keys.issubset(set(data.keys())):
        return None

    return TaskSpec.from_dict(data)


PYTHONIC_ECOSYSTEM_LOG = ROOT / "runs" / "schemaons" / "pythonic_ecosystem.jsonl"


@dataclass
class PythonicEcosystem:
    """Minimal ecosystem loop for Pythonic tasks and solver Schemaons.

    - `tasks`: mapping from task_id -> TaskSpec.
    - `solvers`: mapping from schemaon_id -> Schemaon (configured as solver).
    - Fitness for a solver on a task is the fraction of property-based
      tests passed using PythonicFitnessEvaluator.
    """

    tasks: Dict[str, TaskSpec] = field(default_factory=dict)
    solvers: Dict[str, Schemaon] = field(default_factory=dict)
    history: List[Dict[str, Any]] = field(default_factory=list)
    evaluator: PythonicFitnessEvaluator = field(default_factory=PythonicFitnessEvaluator)
    task_schemaon: Optional[TaskSchemaon] = None

    def tick(self, num_tests: int = 20, timeout_ms: int = 1000) -> Dict[str, Any]:
        """Run one evaluation tick across all solvers and tasks.

        Returns a record containing:
        - fitness_matrix[solver_id][task_id] = fitness (0.0–1.0)
        - avg_fitness_per_solver
        """

        fitness_matrix: Dict[str, Dict[str, float]] = {}
        avg_fitness: Dict[str, float] = {}

        for sid, solver in self.solvers.items():
            row: Dict[str, float] = {}
            for tid, task in self.tasks.items():
                # Ask solver Schemaon to propose code for this task.
                try:
                    raw = solver.process(task.to_dict())
                except Exception:
                    code = ""
                else:
                    code = str(raw.get("function_code", ""))

                if not code.strip():
                    score = 0.0
                else:
                    try:
                        result = self.evaluator.evaluate_solver(
                            candidate_code=code,
                            task=task,
                            num_tests=num_tests,
                            timeout_ms=timeout_ms,
                        )
                        score = result.fitness
                    except Exception:
                        score = 0.0
                row[tid] = score
            fitness_matrix[sid] = row
            avg_fitness[sid] = sum(row.values()) / float(len(row) or 1)

        # Per-task average fitness for logging / potential task evolution,
        # and a simple task-level "quality" signal.
        task_avg_fitness: Dict[str, float] = {}
        task_constraint_only: Dict[str, bool] = {}
        task_quality: Dict[str, float] = {}
        for tid, task in self.tasks.items():
            vals = [fitness_matrix.get(sid, {}).get(tid, 0.0) for sid in self.solvers]
            avg = sum(vals) / float(len(vals) or 1)
            task_avg_fitness[tid] = avg

            # Heuristic: prefer tasks whose oracles pass the constraint-only
            # validator and whose average solver fitness is non-degenerate
            # (i.e., not all 0.0 or all 1.0).
            oracle_src = task.verification_oracle.python_lambda or ""
            is_constraint = bool(oracle_src and is_constraint_only_oracle(oracle_src))
            task_constraint_only[tid] = is_constraint
            difficulty_score = 1.0 - abs(avg - 0.5) * 2.0  # peak at avg=0.5
            difficulty_score = max(0.0, min(1.0, difficulty_score))
            task_quality[tid] = difficulty_score if is_constraint else 0.0

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "generation": len(self.history),
            "num_solvers": len(self.solvers),
            "num_tasks": len(self.tasks),
            "fitness_matrix": fitness_matrix,
            "avg_fitness": avg_fitness,
            "task_avg_fitness": task_avg_fitness,
            "task_constraint_only": task_constraint_only,
            "task_quality": task_quality,
        }
        self.history.append(record)

        PYTHONIC_ECOSYSTEM_LOG.parent.mkdir(parents=True, exist_ok=True)
        with PYTHONIC_ECOSYSTEM_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        return record

    def evolve_once(
        self,
        keep_fraction: float = 0.7,
        num_tests: int = 20,
        timeout_ms: int = 1000,
    ) -> Dict[str, Any]:
        """Run one evaluation tick and then evolve solver prompts.

        - Keeps the top `keep_fraction` of solvers by average fitness.
        - Mutates prompts for survivors using `mutate_prompt` to spawn
          new variants.
        - Logs an evolution event to the same ecosystem log.
        """

        record = self.tick(num_tests=num_tests, timeout_ms=timeout_ms)
        avg_fitness: Dict[str, float] = record["avg_fitness"]
        task_avg_fitness: Dict[str, float] = record.get("task_avg_fitness", {})

        if not avg_fitness:
            return {"generation": record["generation"], "spawned": [], "culled": []}

        # Sort solvers by fitness ascending (worst first).
        ranked = sorted(avg_fitness.items(), key=lambda kv: kv[1])
        keep_n = max(1, int(round(len(ranked) * keep_fraction)))
        keep_ids = {sid for sid, _ in ranked[-keep_n:]}

        culled: List[str] = []
        for sid, _ in ranked[:-keep_n]:
            if sid in self.solvers:
                del self.solvers[sid]
                culled.append(sid)

        # Spawn one mutated variant per survivor.
        spawned: List[str] = []
        from uuid import uuid4

        for sid in keep_ids:
            parent = self.solvers.get(sid)
            if parent is None:
                continue
            new_prompt = mutate_prompt(parent.system_prompt)
            if not new_prompt or new_prompt == parent.system_prompt:
                continue
            variant_id = uuid4().hex[:8]
            child = Schemaon(
                id=variant_id,
                input_schema=parent.input_schema,
                system_prompt=new_prompt,
                output_schema=parent.output_schema,
            )
            self.solvers[child.id] = child
            spawned.append(child.id)

        # Optional: evolve tasks via TaskSchemaon when available.
        spawned_tasks: List[str] = []
        culled_tasks: List[str] = []
        if self.tasks:
            # Choose a source task biased toward "interesting" ones.
            interesting: List[tuple[str, float]] = []
            for tid, avg in task_avg_fitness.items():
                if 0.2 <= avg <= 0.8:
                    interesting.append((tid, avg))
            if interesting:
                source_tid = min(interesting, key=lambda kv: abs(kv[1] - 0.5))[0]
            else:
                source_tid = next(iter(self.tasks.keys()))

            base_task = self.tasks[source_tid]

            # Try LLM-based mutation via TaskSchemaon first.
            variant: Optional[TaskSpec] = None
            if self.task_schemaon is not None:
                instruction = (
                    "Generate a slightly harder or more diverse variant of the "
                    "following computational problem while keeping it solvable "
                    "within modest compute limits.\n\n"
                    f"Description: {base_task.description}\n"
                    f"Input shape: {json.dumps(base_task.input_shape, ensure_ascii=False)}\n"
                    f"Output shape: {json.dumps(base_task.output_shape, ensure_ascii=False)}\n"
                )
                try:
                    variant = self.task_schemaon.generate_task(instruction)
                except Exception:
                    variant = None

            # Deterministic fallback mutation if LLM-based generation fails.
            if variant is None:
                from uuid import uuid4

                new_shape = dict(base_task.input_shape)
                max_size = int(new_shape.get("max_size", 10))
                new_shape["max_size"] = max_size + 5
                variant = TaskSpec(
                    task_id=f"{base_task.task_id}_v{uuid4().hex[:4]}",
                    description=base_task.description + " (harder variant)",
                    input_shape=new_shape,
                    output_shape=base_task.output_shape,
                    verification_oracle=base_task.verification_oracle,
                    examples=base_task.examples,
                )

            self.tasks[variant.task_id] = variant
            spawned_tasks.append(variant.task_id)

            # Cull one task if we now have more than 2 tasks, preferring to
            # remove the least "interesting" (fitness far from 0.5).
            if len(self.tasks) > 2 and task_avg_fitness:
                # Recompute including the new task (defaulting to 0.5).
                all_scores: Dict[str, float] = dict(task_avg_fitness)
                all_scores.setdefault(variant.task_id, 0.5)
                ranked_tasks = sorted(
                    all_scores.items(),
                    key=lambda kv: abs(kv[1] - 0.5),
                    reverse=True,
                )
                tid_cull, _ = ranked_tasks[0]
                if tid_cull in self.tasks and tid_cull != variant.task_id:
                    del self.tasks[tid_cull]
                    culled_tasks.append(tid_cull)

        evo_record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "generation": record["generation"],
            "event": "pythonic_evolution_step",
            "spawned_solvers": spawned,
            "culled_solvers": culled,
            "spawned_tasks": spawned_tasks,
            "culled_tasks": culled_tasks,
        }
        with PYTHONIC_ECOSYSTEM_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(evo_record, ensure_ascii=False) + "\n")

        return evo_record


__all__ = [
    "task_spec_to_ecosystem_task",
    "ecosystem_task_to_task_spec",
    "PythonicEcosystem",
    "PYTHONIC_ECOSYSTEM_LOG",
]

