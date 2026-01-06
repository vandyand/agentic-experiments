"""Demo: PythonicEcosystem evolving solver Schemaons.

This demo:
- Defines a single TaskSpec (sorting integers).
- Seeds a small population of solver Schemaons.
- Runs a few evolution steps where solvers are scored by property-based
  fitness and mutated via prompt evolution.
"""

from __future__ import annotations

import argparse

from biomimicry.pythonic.ecosystem import PythonicEcosystem
from biomimicry.pythonic.schemaons import TaskSchemaon, create_pythonic_solver_schemaon
from biomimicry.pythonic.tasks import TaskSpec, VerificationOracle


def build_sort_task() -> TaskSpec:
    # Constraint-only oracle for sorting:
    # - result must be a list of ints of the same length as inp.
    # - it must be non-decreasing.
    # - it must contain exactly the same multiset of elements as inp,
    #   checked via membership-in-both-directions (without using any
    #   reference-solution helper).
    oracle = VerificationOracle(
        type="python_lambda",
        python_lambda=(
            "lambda result, inp: ("
            "isinstance(result, list) and "
            "len(result) == len(inp) and "
            "all(isinstance(x, int) for x in result) and "
            "all(result[i] <= result[i+1] for i in range(len(result)-1)) and "
            "all(x in result for x in inp) and "
            "all(x in inp for x in result)"
            ")"
        ),
    )
    return TaskSpec(
        task_id="eco_sort",
        description="Sort a list of integers in non-decreasing order.",
        input_shape={
            "type": "List[int]",
            "min_size": 0,
            "max_size": 20,
            "min_value": -10,
            "max_value": 10,
        },
        output_shape={"type": "List[int]"},
        verification_oracle=oracle,
        examples=[{"input": [3, 1, 2], "output": [1, 2, 3]}],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a small PythonicEcosystem evolution demo.")
    parser.add_argument("--generations", type=int, default=3, help="Number of evolution generations to run.")
    parser.add_argument("--num-tests", type=int, default=5, help="Number of property-based tests per solver/task per tick.")
    parser.add_argument("--timeout-ms", type=int, default=800, help="Timeout per solver execution in milliseconds.")
    parser.add_argument("--no-task-evolution", action="store_true", help="Disable task evolution via TaskSchemaon.")
    parser.add_argument("--num-solvers", type=int, default=3, help="Initial number of solver Schemaons to seed.")
    args = parser.parse_args()

    print("== Pythonic Ecosystem demo ==")

    task = build_sort_task()
    eco = PythonicEcosystem()
    eco.tasks[task.task_id] = task

    # Optionally enable TaskSchemaon-based task evolution.
    if not args.no_task_evolution:
        eco.task_schemaon = TaskSchemaon.create()

    # Seed initial solver Schemaons with slightly different ids/prompts.
    num_solvers = max(1, args.num_solvers)
    for i in range(num_solvers):
        sid = f"solver_{i}" if i > 0 else "solver_base"
        s = create_pythonic_solver_schemaon(schemaon_id=sid)
        eco.solvers[s.id] = s

    for gen in range(args.generations):
        print(f"\n--- Generation {gen} ---", flush=True)
        evo = eco.evolve_once(
            keep_fraction=0.7,
            num_tests=args.num_tests,
            timeout_ms=args.timeout_ms,
        )

        # Inspect the latest fitness record for logging.
        rec = eco.history[-1]
        print(
            f"Tick {rec['generation']}: "
            f"{rec['num_solvers']} solvers, {rec['num_tasks']} tasks",
            flush=True,
        )
        for sid, score in rec["avg_fitness"].items():
            print(f"  Solver {sid}: avg_fitness={score:.3f}", flush=True)

        if rec.get("task_avg_fitness"):
            for tid, tscore in rec["task_avg_fitness"].items():
                print(f"  Task {tid}: avg_fitness={tscore:.3f}", flush=True)

        print("Spawned solvers:", evo["spawned_solvers"], flush=True)
        print("Culled solvers:", evo["culled_solvers"], flush=True)
        print("Spawned tasks:", evo.get("spawned_tasks", []), flush=True)
        print("Culled tasks:", evo.get("culled_tasks", []), flush=True)


if __name__ == "__main__":
    main()

