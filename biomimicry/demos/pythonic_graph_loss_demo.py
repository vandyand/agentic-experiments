"""Demo: Loss-based fitness for planted graph clique tasks.

This script exercises:

- The planted graph clique generator (`create_planted_graph_clique_task`).
- The graph constraint language and loss interpreter (`GraphConstraint.evaluate_loss`).
- The `GraphLossFitnessEvaluator`, which turns losses into scalar fitness.

It evaluates two solvers:

1. A **baseline clique solver** that performs an explicit search using
   `itertools.combinations` (should achieve relatively low loss / higher fitness).
2. A **dummy solver** that always returns an empty list (high loss / low fitness).
"""

from __future__ import annotations

from biomimicry.pythonic import (
    create_planted_graph_clique_task,
    GraphLossFitnessEvaluator,
)


BASELINE_SOLVER_CODE = """
def solve(instance):
    # Note: the sandbox pre-imports `itertools` into the global scope;
    # candidate code should use it directly without its own import.
    adj = instance["adjacency"]
    k = instance["k"]
    n = len(adj)
    nodes = range(n)
    for combo in itertools.combinations(nodes, k):
        is_clique = True
        for i in range(k):
            u = combo[i]
            for j in range(i + 1, k):
                v = combo[j]
                if not adj[u][v]:
                    is_clique = False
                    break
            if not is_clique:
                break
        if is_clique:
            return list(combo)
    # Fallback: no clique found
    return []
"""


DUMMY_SOLVER_CODE = """
def solve(instance):
    # Always return an empty certificate.
    return []
"""


def main() -> None:
    print("== Pythonic Graph Loss Demo ==")

    task = create_planted_graph_clique_task(difficulty="easy")
    meta = task.planting_meta
    print("Planted task id:", task.public_task.task_id)
    print("Domain / family:", meta.domain, "/", meta.family)
    print("Graph size range:", meta.graph_n_min, "to", meta.graph_n_max)
    print("Clique size:", meta.clique_size)
    print("Edge prob:", meta.edge_prob)
    print("Graph constraint:", meta.graph_constraint)
    print()

    evaluator = GraphLossFitnessEvaluator()

    for name, code in [
        ("baseline_clique_solver", BASELINE_SOLVER_CODE),
        ("dummy_solver", DUMMY_SOLVER_CODE),
    ]:
        print(f"--- Evaluating {name} ---")
        result = evaluator.evaluate_solver(code, task, num_tests=10, timeout_ms=2000)
        print("  fitness      :", f"{result.fitness:.3f}")
        print("  tests_run    :", result.tests_run)
        print("  zero_loss    :", result.tests_passed)
        print()


if __name__ == "__main__":
    main()

