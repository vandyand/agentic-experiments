"""Demo: Evolutionary loop on planted graph clique tasks with loss-based fitness.

This demo exercises:

- Planted graph clique tasks (`create_planted_graph_clique_task`).
- Graph constraints and loss-based evaluation (`GraphLossFitnessEvaluator`).
- LLM-driven constraint evolution via the CFG tool
  (`evolve_graph_constraint_via_cfg`).
- A simple solver ecosystem using Pythonic solver Schemaons.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

from biomimicry import ROOT
from biomimicry.evolution import mutate_prompt
from biomimicry.pythonic import (
    GraphLossFitnessEvaluator,
    GraphPlantedTaskSchemaon,
    create_pythonic_solver_schemaon,
    graph_constraint_to_string,
)
from biomimicry.pythonic.planted_tasks import PlantedTaskSpec
from biomimicry.schemaon import Schemaon
from biomimicry.schemaon_memory import CapabilitySchemaon, MemoryCapability, add_exemplar_if_good


@dataclass
class SolverState:
    """Track a capability-host Schemaon and its last-known fitness."""

    schemaon: CapabilitySchemaon
    memory: MemoryCapability
    fitness: float = 0.0


def run_generation(
    solvers: Dict[str, SolverState],
    task: PlantedTaskSpec,
    evaluator: GraphLossFitnessEvaluator,
    num_tests: int,
    timeout_ms: int,
) -> tuple[Dict[str, float], Dict[str, Optional[float]]]:
    """Evaluate all solvers on the planted graph task.

    Returns
    -------
    fitness_per_solver, avg_loss_per_solver
    """

    fitness: Dict[str, float] = {}
    avg_losses: Dict[str, Optional[float]] = {}
    for sid, state in solvers.items():
        print(f"    Evaluating solver {sid}...", flush=True)

        code: str = ""
        try:
            raw = state.schemaon.process(task.public_task.to_dict())
            code = str(raw.get("function_code", "") or "")
        except Exception as e:
            print(f"      -> solver generation error: {e!r}", flush=True)
            code = ""

        if not code.strip():
            score = 0.0
            avg_loss = None
            print("      -> no code generated", flush=True)
        else:
            print("      -> candidate solver code:", flush=True)
            for line in code.strip().splitlines():
                print(f"           {line}", flush=True)
            try:
                result = evaluator.evaluate_solver(
                    candidate_code=code,
                    task=task,
                    num_tests=num_tests,
                    timeout_ms=timeout_ms,
                )
                score = result.fitness
                avg_loss = result.avg_loss
                avg_loss_str = (
                    f"{avg_loss:.3f}" if isinstance(avg_loss, (int, float)) else "nan"
                )
                print(
                    f"      -> fitness={score:.3f}, "
                    f"avg_loss={avg_loss_str}, "
                    f"zero_loss={result.tests_passed}/{result.tests_run}",
                    flush=True,
                )

                # If this solver achieved near-perfect performance on this
                # generation's task, treat its code as an exemplar and add it
                # to the solver's memory bank so future generations can build
                # on it.
                add_exemplar_if_good(
                    state.memory,
                    task_id=task.public_task.task_id,
                    description=task.public_task.description,
                    constraint=graph_constraint_to_string(task.planting_meta.graph_constraint),
                    code=code,
                    score=score,
                )
            except Exception as e:
                score = 0.0
                avg_loss = None
                print(f"      -> evaluation error: {e!r}", flush=True)

        state.fitness = score
        fitness[sid] = score
        avg_losses[sid] = avg_loss
    return fitness, avg_losses


def evolve_solvers(
    solvers: Dict[str, SolverState],
    target_population_size: int,
) -> Dict[str, SolverState]:
    """Select top solvers and spawn mutated prompt variants to keep population fixed."""

    if not solvers:
        return solvers

    # Always maintain at least 1 solver and clamp to a positive target size.
    target_population_size = max(1, int(target_population_size))

    # Rank solvers by fitness (ascending) and keep the top 50% (rounded up).
    ranked = sorted(solvers.items(), key=lambda kv: kv[1].fitness)
    keep_n = max(1, (len(ranked) + 1) // 2)
    keep_ids = {sid for sid, _ in ranked[-keep_n:]}

    # Cull losers.
    survivors: Dict[str, SolverState] = {
        sid: state for sid, state in solvers.items() if sid in keep_ids
    }

    # Spawn children from survivors until we reach the target population size.
    from uuid import uuid4

    if not survivors:
        return solvers

    parent_states = list(survivors.values())
    parent_ids = list(survivors.keys())
    parent_count = len(parent_states)

    child_index = 0
    while len(survivors) < target_population_size:
        parent_state = parent_states[child_index % parent_count]
        parent_id = parent_ids[child_index % parent_count]
        child_index += 1

        parent = parent_state.schemaon.inner
        variant_id = uuid4().hex[:8]

        # Try to mutate the prompt; if mutation fails or is unchanged,
        # fall back to a lightweight deterministic tweak so we always
        # produce a distinct child.
        new_prompt = mutate_prompt(parent.system_prompt)
        if not new_prompt or new_prompt == parent.system_prompt:
            new_prompt = (
                parent.system_prompt
                + f"\n\n[Variant {variant_id} derived from {parent_id}: "
                "encourage alternative strategies and attribute-aware reasoning.]"
            )

        child_inner = Schemaon(
            id=variant_id,
            input_schema=parent.input_schema,
            system_prompt=new_prompt,
            output_schema=parent.output_schema,
        )
        # Children inherit a copy of the parent's memory capability so that
        # successful strategies can compound over generations.
        child_memory = MemoryCapability(
            exemplars=list(parent_state.memory.exemplars),
            max_exemplars=parent_state.memory.max_exemplars,
            role_hint=parent_state.memory.role_hint,
        )
        child = CapabilitySchemaon(inner=child_inner, capabilities=[child_memory])
        survivors[variant_id] = SolverState(
            schemaon=child,
            memory=child_memory,
            fitness=0.0,
        )

    return survivors


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Planted graph clique ecosystem demo with loss-based fitness."
    )
    parser.add_argument(
        "--generations",
        type=int,
        default=3,
        help="Number of evolution generations.",
    )
    parser.add_argument(
        "--num-tests",
        type=int,
        default=5,
        help="Number of planted test instances per solver per generation.",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=1000,
        help="Timeout per solver execution in milliseconds.",
    )
    parser.add_argument(
        "--num-solvers",
        type=int,
        default=3,
        help="Initial number of solver Schemaons to seed.",
    )
    parser.add_argument(
        "--difficulty",
        type=str,
        default="hard",
        choices=["easy", "medium", "hard"],
        help="Difficulty level for the initial planted graph task.",
    )

    args = parser.parse_args()

    print("== Pythonic Graph Ecosystem demo (planted clique, loss-based) ==")

    planner = GraphPlantedTaskSchemaon(difficulty=args.difficulty)
    planted_task: PlantedTaskSpec = planner.initial_task(task_id="planted_graph_clique_easy")
    meta = planted_task.planting_meta
    print("Planted task:", planted_task.public_task.task_id)
    print("Difficulty:", meta.difficulty)
    print("Description:", planted_task.public_task.description)
    print("Planting meta:", meta)
    print("Initial graph constraint:", graph_constraint_to_string(meta.graph_constraint))
    print(
        "Note: some graph instances include per-node attributes via "
        "`node_schema` and `node_data` (e.g. weight/color); solvers may "
        "use these attributes in addition to the adjacency matrix.",
        flush=True,
    )

    evaluator = GraphLossFitnessEvaluator()

    # Prepare timestamped log file for offline analysis.
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_dir = ROOT / "runs" / "schemaons" / "pythonic_graph_ecosystem" / run_id
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "log.jsonl"

    # Seed initial solver Schemaons.
    solvers: Dict[str, SolverState] = {}
    num_solvers = max(1, args.num_solvers)
    for i in range(num_solvers):
        sid = f"solver_{i}" if i > 0 else "solver_base"
        base_schemaon = create_pythonic_solver_schemaon(schemaon_id=sid)
        memory_cap = MemoryCapability(max_exemplars=7, role_hint="graph tasks")
        wrapped = CapabilitySchemaon(inner=base_schemaon, capabilities=[memory_cap])
        solvers[sid] = SolverState(schemaon=wrapped, memory=memory_cap, fitness=0.0)

    for gen in range(args.generations):
        print(f"\n--- Generation {gen} ---", flush=True)
        fitness, avg_losses = run_generation(
            solvers,
            planted_task,
            evaluator,
            num_tests=args.num_tests,
            timeout_ms=args.timeout_ms,
        )

        for sid, score in sorted(fitness.items(), key=lambda kv: kv[1], reverse=True):
            print(f"  Solver {sid}: fitness={score:.3f}", flush=True)

        avg_fitness = sum(fitness.values()) / float(len(fitness) or 1)
        print(f"Average solver fitness: {avg_fitness:.3f}", flush=True)

        # Log generation summary for offline analysis.
        record = {
            "generation": gen,
            "constraint": graph_constraint_to_string(planted_task.planting_meta.graph_constraint),
            "solvers": {
                sid: {
                    "fitness": fitness.get(sid, 0.0),
                    "avg_loss": avg_losses.get(sid, None),
                }
                for sid in solvers
            },
            "avg_fitness": avg_fitness,
        }
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        # Evolve solvers.
        solvers = evolve_solvers(solvers, target_population_size=num_solvers)
        print(f"Population size after evolution: {len(solvers)}", flush=True)

        # Evolve the graph constraint via CFG tool using the planner.
        try:
            planted_task = planner.mutate_task(
                planted_task,
                instruction=(
                    "Propose a harder or more structurally interesting constraint "
                    "for the planted clique certificate, while keeping it solvable "
                    "and expressed strictly in the graph constraint grammar. Prefer "
                    "combinations of predicates (connected / acyclic / bipartite / "
                    "independent_set_size / path_length / max_degree / component_count "
                    "/ all_nodes_weight / clique_same_color) that create non-trivial "
                    "trade-offs and that reduce the advantage of a single naive "
                    "DFS/backtracking template. Avoid merely incrementing numeric "
                    "thresholds; instead, introduce new logical structure using "
                    "AND/OR/NOT over the existing predicates. When the current "
                    "constraint lacks any attribute-based predicates, you should "
                    "add at least one of `all_nodes_weight >= k` or `clique_same_color` "
                    "so that solvers must reason about node attributes as well as "
                    "topology."
                ),
            )
            print(
                "Updated graph constraint:",
                graph_constraint_to_string(planted_task.planting_meta.graph_constraint),
            )
        except Exception as e:
            print(f"Constraint evolution error (keeping current constraint): {e!r}")


if __name__ == "__main__":
    main()

