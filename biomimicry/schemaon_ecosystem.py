"""SchemaonEcosystem – co-evolving Schemaons and tasks (Phase 4.1 core).

This module implements the core data structures and a single `tick`
for the SchemaonEcosystem described in the Schemaon pivot docs:

- `Schemaons` are schema-bound reasoning units (see `schemaon.py`).
- `Tasks` are schemaon-like problems, currently represented as
  dataclasses with:
    - `id`
    - `input_template` (dict fed into Schemaons)
    - `description` (human-readable)
    - `expected_schema` (placeholder for richer judging later)
- `SchemaonEcosystem.tick()`:
    - Runs all Schemaons on all tasks' `input_template`.
    - Computes a simple fitness matrix based on success/failure.
    - Logs each generation to `runs/schemaons/ecosystem.jsonl`.

Later phases (4.2+) will add intrinsic motivations (surprise,
empowerment, skill progress) and co-evolution dynamics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from statistics import mean, variance
from typing import Any, Dict, List

from . import ROOT
from .schemaon import Schemaon
from .evolution import mutate_prompt, crossover_prompts
from .llm_backend import OpenAIJSONClient, LLMBackendError


ECOSYSTEM_LOG_PATH = ROOT / "runs" / "schemaons" / "ecosystem.jsonl"
TASK_EVOLUTION_SCHEMA_PATH = ROOT / "schemas" / "biomimicry" / "task_evolution.schema.json"


@dataclass
class Task:
    """Schemaon-like task description.

    In future phases, tasks may be represented directly as Schemaons
    (task-as-Schemaon). For now we use a simpler dataclass that is
    explicitly schemaon-shaped: an input template, an optional expected
    schema, and a description.
    """

    id: str
    input_template: Dict[str, Any]
    description: str
    expected_schema: Dict[str, Any] | None = None


@dataclass
class SchemaonEcosystem:
    """Schemaons (agents) and tasks (problems) in a shared ecosystem."""

    schemaons: Dict[str, Schemaon] = field(default_factory=dict)
    tasks: Dict[str, Task] = field(default_factory=dict)
    history: List[Dict[str, Any]] = field(default_factory=list)
    # Optional explicit pairing from task_id -> schemaon_id for POET-style dynamics.
    pairings: Dict[str, str] = field(default_factory=dict)

    def tick(self) -> Dict[str, Any]:
        """Run one ecosystem generation: fitness matrix + intrinsic metrics.

        Current behavior (Phase 4.1–4.3 skeleton):
        - For each Schemaon and each Task:
          - Try `schemaon.process(task.input_template)`.
          - Fitness 1.0 on success, 0.0 on any exception.
          - Capture successful outputs for later empowerment estimates.
        - Aggregate fitness into:
          - `fitness_matrix[schemaon_id][task_id]`
          - `avg_fitness_per_schemaon`
        - Compute simple intrinsic metrics per Schemaon:
          - surprise, progress, empowerment, and a composite score.
        - Log a JSON row to `runs/schemaons/ecosystem.jsonl`.
        - NOTE: Co-evolution (spawning/culling) will be layered on in
          subsequent Phase 4.3 steps.
        """

        ECOSYSTEM_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

        fitness_matrix: Dict[str, Dict[str, float]] = {}
        avg_fitness: Dict[str, float] = {}
        outputs: Dict[tuple[str, str], Any] = {}

        # Step 1: fitness and outputs.
        for sid, schemaon in self.schemaons.items():
            row: Dict[str, float] = {}
            for tid, task in self.tasks.items():
                score = 0.0
                try:
                    out = schemaon.process(task.input_template)
                    score = 1.0
                    outputs[(sid, tid)] = out
                except Exception:
                    outputs[(sid, tid)] = None
                row[tid] = score
            fitness_matrix[sid] = row
            if row:
                avg_fitness[sid] = sum(row.values()) / len(row)
            else:
                avg_fitness[sid] = 0.0

        # Step 2: per-task average fitness for this generation.
        task_avg_fitness: Dict[str, float] = {}
        for tid in self.tasks:
            vals = [fitness_matrix.get(sid, {}).get(tid, 0.0) for sid in self.schemaons]
            task_avg_fitness[tid] = sum(vals) / len(vals) if vals else 0.0

        # Step 3: intrinsic metrics per Schemaon.
        intrinsic_scores: Dict[str, Dict[str, float]] = {}
        prev_avg = self.history[-1].get("avg_fitness", {}) if self.history else {}
        prev_task_avg = self.history[-1].get("task_avg_fitness", {}) if self.history else {}

        for sid, row in fitness_matrix.items():
            scores = list(row.values())
            if len(scores) > 1:
                try:
                    surpr = variance(scores) / (mean(scores) + 1e-6)
                except Exception:
                    surpr = 0.0
            else:
                surpr = 0.0

            last_avg = float(prev_avg.get(sid, 0.0) or 0.0)
            this_avg = float(avg_fitness.get(sid, 0.0) or 0.0)
            progress = max(0.0, this_avg - last_avg)

            # Empowerment proxy: diversity of successful outputs across tasks.
            seen = set()
            succ_count = 0
            for tid in self.tasks:
                out = outputs.get((sid, tid))
                if out is not None:
                    succ_count += 1
                    seen.add(json.dumps(out, sort_keys=True, ensure_ascii=False))
            empowerment = 0.0
            if succ_count > 0:
                empowerment = len(seen) / float(succ_count)

            composite = 0.3 * surpr + 0.5 * progress + 0.2 * empowerment

            intrinsic_scores[sid] = {
                "surprise": surpr,
                "progress": progress,
                "empowerment": empowerment,
                "composite": composite,
            }

        # Step 4: per-task learning progress (task-level view).
        task_progress: Dict[str, float] = {}
        for tid, this_avg in task_avg_fitness.items():
            last = float(prev_task_avg.get(tid, 0.0) or 0.0)
            task_progress[tid] = this_avg - last

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "generation": len(self.history),
            "num_schemaons": len(self.schemaons),
            "num_tasks": len(self.tasks),
            "fitness_matrix": fitness_matrix,
            "avg_fitness": avg_fitness,
            "task_avg_fitness": task_avg_fitness,
            "task_progress": task_progress,
            "intrinsic_scores": intrinsic_scores,
        }
        self.history.append(record)

        with ECOSYSTEM_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        return record

    # --- Phase 4.3: Co-evolution (spawning & culling) -----------------------

    def evolve_once(
        self,
        schemaon_keep_fraction: float = 0.7,
        task_keep_fraction: float = 0.7,
    ) -> Dict[str, Any]:
        """Run one evaluation tick and then perform a simple co-evolution step.

        Steps:
        1. Run `tick()` to compute fitness and intrinsic metrics (and log them).
        2. Spawn new Schemaon variants from top-intrinsic performers
           (prompt mutations via `mutate_prompt`).
        3. Spawn new Task variants from tasks with non-trivial average
           fitness (near 0.5), using simple template/description tweaks.
        4. Cull lowest-fitness Schemaons and tasks based on the latest
           fitness matrix.
        5. Log an evolution event row to `ecosystem.jsonl`.
        """

        # Ensure we have a fresh evaluation record.
        record = self.tick()
        fitness_matrix: Dict[str, Dict[str, float]] = record["fitness_matrix"]
        avg_fitness: Dict[str, float] = record["avg_fitness"]
        intrinsic_scores: Dict[str, Dict[str, float]] = record["intrinsic_scores"]

        spawned_schemaons: List[str] = []
        culled_schemaons: List[str] = []
        spawned_tasks: List[str] = []
        culled_tasks: List[str] = []

        # 1) Spawn Schemaon variants from top intrinsic scorers (mutation + crossover).
        if intrinsic_scores:
            ranked = sorted(
                intrinsic_scores.items(),
                key=lambda kv: kv[1].get("composite", 0.0),
                reverse=True,
            )
            keep_n = max(1, int(round(len(ranked) * schemaon_keep_fraction)))
            top_ids = [sid for sid, _ in ranked[:keep_n]]

            # Prompt mutations.
            for sid in top_ids:
                parent = self.schemaons.get(sid)
                if parent is None:
                    continue
                new_prompt = mutate_prompt(parent.system_prompt)
                if not new_prompt or new_prompt == parent.system_prompt:
                    continue

                # Simple id scheme: parent id with suffix avoided;
                # use a short UUID to ensure uniqueness.
                from uuid import uuid4

                variant_id = uuid4().hex[:8]
                variant = Schemaon(
                    id=variant_id,
                    input_schema=parent.input_schema,
                    system_prompt=new_prompt,
                    output_schema=parent.output_schema,
                )
                self.schemaons[variant.id] = variant
                spawned_schemaons.append(variant.id)

            # Prompt crossovers between top Schemaons (pairwise neighbors).
            if len(top_ids) >= 2:
                from uuid import uuid4

                for i in range(len(top_ids) - 1):
                    sid_a = top_ids[i]
                    sid_b = top_ids[i + 1]
                    parent_a = self.schemaons.get(sid_a)
                    parent_b = self.schemaons.get(sid_b)
                    if parent_a is None or parent_b is None:
                        continue
                    child_prompt = crossover_prompts(parent_a.system_prompt, parent_b.system_prompt)
                    if not child_prompt:
                        continue
                    child_id = uuid4().hex[:8]
                    child = Schemaon(
                        id=child_id,
                        input_schema=parent_a.input_schema,
                        system_prompt=child_prompt,
                        output_schema=parent_a.output_schema,
                    )
                    self.schemaons[child.id] = child
                    spawned_schemaons.append(child.id)

        # 2) Spawn Task variants from non-trivial tasks (avg fitness ~ 0.5).
        # Compute average fitness per task across Schemaons.
        task_avg_fitness: Dict[str, float] = {}
        for tid in self.tasks:
            vals = [fitness_matrix.get(sid, {}).get(tid, 0.0) for sid in self.schemaons]
            if vals:
                task_avg_fitness[tid] = sum(vals) / len(vals)
            else:
                task_avg_fitness[tid] = 0.0

        if task_avg_fitness:
            # Define task "quality" as closeness to 0.5 (neither trivial nor impossible).
            task_quality = {
                tid: 1.0 - min(1.0, abs(avg - 0.5) * 2.0)
                for tid, avg in task_avg_fitness.items()
            }
            ranked_tasks = sorted(task_quality.items(), key=lambda kv: kv[1], reverse=True)
            keep_tasks_n = max(1, int(round(len(ranked_tasks) * task_keep_fraction)))
            top_task_ids = [tid for tid, _ in ranked_tasks[:keep_tasks_n]]

            for tid in top_task_ids:
                parent_t = self.tasks.get(tid)
                if parent_t is None:
                    continue
                variant_task = self._mutate_task_llm(parent_t)
                if variant_task is None:
                    continue
                self.tasks[variant_task.id] = variant_task
                spawned_tasks.append(variant_task.id)

        # 3) Cull lowest-fitness Schemaons.
        if avg_fitness:
            # Use a learning-progress-aware score for culling:
            # low (avg_fitness + progress) are weakest.
            sorted_schemaons = sorted(
                avg_fitness.items(),
                key=lambda kv: kv[1]
                + intrinsic_scores.get(kv[0], {}).get("progress", 0.0),
            )
            cull_n = max(1, int(round(len(sorted_schemaons) * (1.0 - schemaon_keep_fraction))))
            for sid, _ in sorted_schemaons[:cull_n]:
                if sid in self.schemaons:
                    del self.schemaons[sid]
                    culled_schemaons.append(sid)

        # 4) Cull lowest-fitness tasks.
        if task_avg_fitness:
            # Prefer to keep tasks where fitness is neither too low nor
            # saturated, and where progress is non-trivial. Here we simply
            # cull by (avg_fitness + progress) ascending.
            task_progress = record.get("task_progress", {})
            sorted_tasks = sorted(
                task_avg_fitness.items(),
                key=lambda kv: kv[1] + float(task_progress.get(kv[0], 0.0) or 0.0),
            )
            cull_tasks_n = max(1, int(round(len(sorted_tasks) * (1.0 - task_keep_fraction))))
            for tid, _ in sorted_tasks[:cull_tasks_n]:
                if tid in self.tasks:
                    del self.tasks[tid]
                    culled_tasks.append(tid)

        # 5) Update environment/task pairings based on latest fitness.
        pairings_before = dict(self.pairings)
        pairings_after = self.update_pairings()

        # 6) Log evolution summary as a separate event row.
        evo_record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "generation": len(self.history) - 1,
            "event": "evolution_step",
            "schemaon_spawned": spawned_schemaons,
            "schemaon_culled": culled_schemaons,
            "task_spawned": spawned_tasks,
            "task_culled": culled_tasks,
            "pairings_before": pairings_before,
            "pairings_after": pairings_after,
        }
        with ECOSYSTEM_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(evo_record, ensure_ascii=False) + "\n")

        return evo_record

    # --- Phase 5.1: Environment/Task pairing & transfer ----------------------

    def update_pairings(self) -> Dict[str, str]:
        """Update explicit task→Schemaon pairings based on the latest fitness.

        Strategy:
        - For each task, select the Schemaon with the highest fitness on that
          task; break ties using intrinsic composite score when available.
        - If all Schemaons score 0.0 for a task, leave its pairing unchanged
          (or unset if none existed).
        - Returns the new pairings dict.
        """

        if not self.history:
            return self.pairings

        last_record = self.history[-1]
        fitness_matrix: Dict[str, Dict[str, float]] = last_record.get("fitness_matrix", {})
        intrinsic_scores: Dict[str, Dict[str, float]] = last_record.get("intrinsic_scores", {})

        new_pairings: Dict[str, str] = dict(self.pairings)

        for tid in self.tasks:
            best_sid: str | None = None
            best_score: float = -1.0
            best_composite: float = float("-inf")

            for sid in self.schemaons:
                score = fitness_matrix.get(sid, {}).get(tid, 0.0)
                comp = intrinsic_scores.get(sid, {}).get("composite", 0.0)
                if score > best_score or (score == best_score and comp > best_composite):
                    best_sid = sid
                    best_score = score
                    best_composite = comp

            # Only update if some Schemaon has positive fitness.
            if best_sid is not None and best_score > 0.0:
                new_pairings[tid] = best_sid

        self.pairings = new_pairings
        return new_pairings

    def _mutate_task_llm(self, task: Task) -> Task | None:
        """LLM-based task mutation (hard error on failure).

        Uses `task_evolution.schema.json` and `OpenAIJSONClient` to propose
        a new `input_template` and `description` for the task.

        If schema loading or the LLM call fails, this method raises rather
        than silently falling back, so that evolution issues are surfaced
        explicitly.
        """

        # Load evolution schema (hard requirement).
        try:
            with TASK_EVOLUTION_SCHEMA_PATH.open("r", encoding="utf-8") as f:
                schema = json.load(f)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load task evolution schema from {TASK_EVOLUTION_SCHEMA_PATH!s}"
            ) from exc

        system_prompt = (
            "You mutate tasks for a SchemaonEcosystem where Schemaons are "
            "strict JSON-schema-constrained reasoning units.\n"
            "Given a current task, propose a variant that is slightly "
            "harder or different but preserves the overall structure and "
            "goal. You MUST respond strictly as JSON conforming to the "
            "TaskEvolutionResult schema (fields new_input_template and "
            "new_description)."
        )
        user_prompt = (
            "Here is the current task:\n\n"
            f"ID: {task.id}\n"
            f"Description: {task.description}\n"
            "Input template JSON:\n"
            f"{json.dumps(task.input_template, indent=2, ensure_ascii=False)}\n\n"
            "Produce a single mutated task."
        )

        client = OpenAIJSONClient()
        try:
            result = client.complete_json(
                schema=schema,
                prompt=user_prompt,
                system_prompt=system_prompt,
            )
        except LLMBackendError as exc:
            raise RuntimeError("LLM-based task mutation failed") from exc

        new_template = result.get("new_input_template")
        new_desc = result.get("new_description")
        if not (isinstance(new_template, dict) and isinstance(new_desc, str) and new_desc.strip()):
            raise RuntimeError("TaskEvolutionResult missing or invalid new_input_template/new_description")

        from uuid import uuid4

        return Task(
            id=uuid4().hex[:8],
            input_template=new_template,
            description=new_desc.strip(),
            expected_schema=task.expected_schema,
        )


__all__ = ["Task", "SchemaonEcosystem", "ECOSYSTEM_LOG_PATH"]

