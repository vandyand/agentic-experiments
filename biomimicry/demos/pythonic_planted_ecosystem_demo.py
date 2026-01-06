"""Demo: Evolutionary loop on planted certifier tasks (subset-sum).

This demo exercises the tester–planter stack end-to-end in an
evolution-like setting:

- Seed a planted subset-sum task using `create_planted_subset_sum_task`.
- Seed a small population of solver Schemaons.
- For a few generations:
  - Ask each solver Schemaon to propose solver code.
  - Score each solver using `PlantedPythonicFitnessEvaluator` over
    planted instances of the task.
  - Keep the top fraction of solvers and spawn mutated prompt variants.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Dict, List, Optional

from biomimicry.evolution import mutate_prompt
from biomimicry.pythonic.fitness import PlantedPythonicFitnessEvaluator
from biomimicry.pythonic.planted_tasks import PlantedTaskSpec, create_planted_subset_sum_task
from biomimicry.pythonic.schemaons import create_pythonic_solver_schemaon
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
    evaluator: PlantedPythonicFitnessEvaluator,
    num_tests: int,
    timeout_ms: int,
) -> Dict[str, float]:
    """Evaluate all solvers on the planted task and return fitness per solver id."""

    fitness: Dict[str, float] = {}
    for sid, state in solvers.items():
        print(f"    Evaluating solver {sid}...", flush=True)

        code: str = ""
        gen_error: Optional[str] = None
        try:
            raw = state.schemaon.process(task.public_task.to_dict())
            code = str(raw.get("function_code", "") or "")
        except Exception as e:  # LLM / hydration failure
            gen_error = repr(e)
            code = ""

        if not code.strip():
            score = 0.0
            print(f"      -> no code generated (error={gen_error})", flush=True)
        else:
            preview = code.strip().splitlines()[0][:120]
            print(f"      -> code preview: {preview!r}", flush=True)
            try:
                result = evaluator.evaluate_solver(
                    candidate_code=code,
                    task=task,
                    num_tests=num_tests,
                    timeout_ms=timeout_ms,
                )
                score = result.fitness
                print(
                    f"      -> fitness={score:.3f} "
                    f"(tests_passed={result.tests_passed}/{result.tests_run})",
                    flush=True,
                )

                # Treat high-fitness solutions as exemplars and add them to
                # the solver's memory bank so that future generations can
                # reference and adapt them.
                add_exemplar_if_good(
                    state.memory,
                    task_id=task.public_task.task_id,
                    description=task.public_task.description,
                    code=code,
                    score=score,
                )
            except Exception as e:
                score = 0.0
                print(f"      -> evaluation error: {e!r}", flush=True)

        state.fitness = score
        fitness[sid] = score
    return fitness


def evolve_solvers(
    solvers: Dict[str, SolverState],
    keep_fraction: float,
) -> Dict[str, SolverState]:
    """Select top solvers and spawn mutated prompt variants."""

    if not solvers:
        return solvers

    ranked = sorted(solvers.items(), key=lambda kv: kv[1].fitness)
    keep_n = max(1, int(round(len(ranked) * keep_fraction)))
    keep_ids = {sid for sid, _ in ranked[-keep_n:]}

    # Cull losers
    survivors: Dict[str, SolverState] = {
        sid: state for sid, state in solvers.items() if sid in keep_ids
    }

    # Spawn one mutated child per survivor
    from uuid import uuid4

    for sid, state in list(survivors.items()):
        parent = state.schemaon.inner
        new_prompt = mutate_prompt(parent.system_prompt)
        if not new_prompt or new_prompt == parent.system_prompt:
            continue
        variant_id = uuid4().hex[:8]
        child_inner = Schemaon(
            id=variant_id,
            input_schema=parent.input_schema,
            system_prompt=new_prompt,
            output_schema=parent.output_schema,
        )
        child_memory = MemoryCapability(
            exemplars=list(state.memory.exemplars),
            max_exemplars=state.memory.max_exemplars,
            role_hint=state.memory.role_hint,
        )
        child = CapabilitySchemaon(inner=child_inner, capabilities=[child_memory])
        survivors[variant_id] = SolverState(
            schemaon=child,
            memory=child_memory,
            fitness=0.0,
        )

    return survivors


def main() -> None:
    parser = argparse.ArgumentParser(description="Planted subset-sum Pythonic ecosystem demo.")
    parser.add_argument(
        "--generations",
        type=int,
        default=3,
        help="Number of evolution generations to run.",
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
        default="easy",
        choices=["easy", "medium", "hard"],
        help="Difficulty level for the planted subset-sum task.",
    )

    args = parser.parse_args()

    print("== Pythonic Planted Ecosystem demo (subset-sum) ==")

    planted_task: PlantedTaskSpec = create_planted_subset_sum_task(
        task_id=f"planted_subset_sum_{args.difficulty}",
        difficulty=args.difficulty,
    )
    print("Planted task:", planted_task.public_task.task_id)
    print("Description:", planted_task.public_task.description)
    print("Planting meta:", planted_task.planting_meta)
    print("Oracle:", planted_task.public_task.verification_oracle.python_lambda)

    evaluator = PlantedPythonicFitnessEvaluator()

    # Seed initial solver Schemaons.
    solvers: Dict[str, SolverState] = {}
    num_solvers = max(1, args.num_solvers)
    for i in range(num_solvers):
        sid = f"solver_{i}" if i > 0 else "solver_base"
        base_schemaon = create_pythonic_solver_schemaon(schemaon_id=sid)
        memory_cap = MemoryCapability(max_exemplars=7, role_hint="planted tasks")
        wrapped = CapabilitySchemaon(inner=base_schemaon, capabilities=[memory_cap])
        solvers[sid] = SolverState(schemaon=wrapped, memory=memory_cap, fitness=0.0)

    for gen in range(args.generations):
        print(f"\n--- Generation {gen} ---", flush=True)
        fitness = run_generation(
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

        solvers = evolve_solvers(solvers, keep_fraction=0.7)
        print(f"Population size after evolution: {len(solvers)}", flush=True)


if __name__ == "__main__":
    main()

