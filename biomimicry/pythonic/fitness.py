"""Fitness evaluation utilities for the pythonic layer.

These helpers turn property-based test outcomes into scalar fitness
scores suitable for use in SchemaonEcosystem or custom loops.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .tasks import TaskSpec, check_solution, generate_tests_from_task
from .planted_tasks import PlantedTaskSpec
from .planted_tasks import PlantingMeta  # re-exported via __all__ in planted_tasks
from .graph_constraints import GraphConstraint, make_connected_and_clique_constraint
from .constraint_genomes import ConstraintGenome
from .sandbox import run_solver_with_timeout, SandboxError


@dataclass
class PythonicFitnessResult:
    """Summary of solver performance on a TaskSpec."""

    fitness: float
    tests_run: int
    tests_passed: int
    # Optional: average loss for loss-based evaluators (e.g., graph tasks).
    # For boolean pass/fail evaluators this is left as None.
    avg_loss: float | None = None


class PythonicFitnessEvaluator:
    """Compute fitness scores for candidate solvers on generic Pythonic tasks.

    Fitness is defined as the fraction of property-based tests passed
    (0.0–1.0). Timeouts, sandbox errors, or oracle failures are treated
    as test failures.
    """

    def evaluate_solver(
        self,
        candidate_code: str,
        task: TaskSpec,
        num_tests: int = 50,
        timeout_ms: int = 1000,
    ) -> PythonicFitnessResult:
        """Return fitness summary based on property-based tests."""

        tests = generate_tests_from_task(task, num_tests=num_tests)
        passed = 0
        for t in tests:
            if check_solution(candidate_code, t, timeout_ms=timeout_ms):
                passed += 1

        total = max(1, len(tests))
        fitness = passed / float(total)
        return PythonicFitnessResult(
            fitness=fitness,
            tests_run=total,
            tests_passed=passed,
            avg_loss=None,
        )


class PlantedPythonicFitnessEvaluator:
    """Compute fitness scores for candidate solvers on planted certifier tasks.

    This variant uses `PlantedTaskSpec.generate_test_case()` to ensure that
    all tests are drawn from the planted distribution (guaranteed-solution
    regime) instead of generic shape-based sampling.
    """

    def evaluate_solver(
        self,
        candidate_code: str,
        task: PlantedTaskSpec,
        num_tests: int = 50,
        timeout_ms: int = 1000,
    ) -> PythonicFitnessResult:
        """Return fitness summary based on planted certifier tests."""

        passed = 0
        total = max(1, num_tests)
        for _ in range(total):
            test_case = task.generate_test_case()
            if check_solution(candidate_code, test_case, timeout_ms=timeout_ms):
                passed += 1

        fitness = passed / float(total)
        return PythonicFitnessResult(
            fitness=fitness,
            tests_run=total,
            tests_passed=passed,
            avg_loss=None,
        )


class GraphLossFitnessEvaluator:
    """Loss-based fitness for planted graph tasks using GraphConstraint.

    This evaluator interprets the attached `PlantingMeta.graph_constraint`
    (or a default `connected AND clique_size >= k` when absent) as a
    **loss function** over solver outputs:

    - For each planted test instance, the solver is run to produce a
      candidate certificate (list of node indices).
    - The graph constraint's `evaluate_loss(...)` method is used to
      compute a non-negative loss value.
    - Losses are averaged across tests and mapped to a fitness scalar
      in (0, 1] via `fitness = 1 / (1 + avg_loss)`.

    Boolean pass/fail can be recovered from loss==0 when needed, but
    the primary signal is continuous.
    """

    def _get_graph_constraint(self, meta: PlantingMeta) -> GraphConstraint:
        if meta.graph_constraint is not None:
            return meta.graph_constraint
        # Fallback: interpret the planted clique definition as the
        # logical constraint (connected AND clique_size >= k).
        return make_connected_and_clique_constraint(meta.clique_size)

    def evaluate_solver(
        self,
        candidate_code: str,
        task: PlantedTaskSpec,
        num_tests: int = 20,
        timeout_ms: int = 1000,
    ) -> PythonicFitnessResult:
        """Evaluate a solver on a planted *graph* task using loss-based fitness.

        Parameters
        ----------
        candidate_code:
            Python source defining a `solve(input_data)` function.
        task:
            A `PlantedTaskSpec` whose `planting_meta.domain == "graph"`.
        num_tests:
            Number of planted instances to sample.
        timeout_ms:
            Per-test timeout for solver execution.
        """

        if task.planting_meta.domain != "graph":
            raise ValueError(
                f"GraphLossFitnessEvaluator only supports graph tasks; got domain="
                f"{task.planting_meta.domain!r}"
            )

        meta = task.planting_meta
        constraint = self._get_graph_constraint(meta)

        total_tests = max(1, num_tests)
        total_loss = 0.0
        zero_loss_count = 0

        for _ in range(total_tests):
            test_case = task.generate_test_case()
            instance = test_case.input  # {"adjacency": ..., "k": ...}

            try:
                result = run_solver_with_timeout(
                    candidate_code,
                    instance,
                    timeout_ms=timeout_ms,
                )
            except SandboxError:
                # Treat sandbox violations or timeouts as high loss.
                loss = float(meta.graph_n_max + meta.clique_size)
            except Exception:
                loss = float(meta.graph_n_max + meta.clique_size)
            else:
                adjacency = instance.get("adjacency")
                if adjacency is None:
                    # Should not happen for graph_clique, but be defensive.
                    loss = float(meta.graph_n_max + meta.clique_size)
                else:
                    candidate_nodes = result if isinstance(result, list) else []
                    node_data = instance.get("node_data")
                    try:
                        loss = constraint.evaluate_loss(adjacency, candidate_nodes, node_data=node_data)
                    except Exception:
                        loss = float(meta.graph_n_max + meta.clique_size)

            total_loss += loss
            if loss == 0.0:
                zero_loss_count += 1

        avg_loss = total_loss / float(total_tests)
        fitness = 1.0 / (1.0 + avg_loss)
        return PythonicFitnessResult(
            fitness=fitness,
            tests_run=total_tests,
            tests_passed=zero_loss_count,
            avg_loss=avg_loss,
        )


class GenomeGraphLossEvaluator:
    """Loss-based fitness for graph tasks using a `ConstraintGenome`.

    This evaluator mirrors `GraphLossFitnessEvaluator` but delegates the
    loss computation to a Python-based `ConstraintGenome` instead of a
    `GraphConstraint` AST. It is intended for experiments where
    constraints themselves evolve as Python code.
    """

    def __init__(self, constraint: ConstraintGenome) -> None:
        self.constraint = constraint

    def evaluate_solver(
        self,
        candidate_code: str,
        task: PlantedTaskSpec,
        num_tests: int = 20,
        timeout_ms: int = 1000,
    ) -> PythonicFitnessResult:
        """Evaluate a solver on a planted *graph* task using a genome loss.

        Parameters
        ----------
        candidate_code:
            Python source defining a `solve(input_data)` function.
        task:
            A `PlantedTaskSpec` whose `planting_meta.domain == "graph"`.
        num_tests:
            Number of planted instances to sample.
        timeout_ms:
            Per-test timeout for solver execution.
        """

        if task.planting_meta.domain != "graph":
            raise ValueError(
                f"GenomeGraphLossEvaluator only supports graph tasks; got domain="
                f"{task.planting_meta.domain!r}"
            )

        meta = task.planting_meta

        total_tests = max(1, num_tests)
        total_loss = 0.0
        zero_loss_count = 0

        for _ in range(total_tests):
            test_case = task.generate_test_case()
            instance = test_case.input

            try:
                result = run_solver_with_timeout(
                    candidate_code,
                    instance,
                    timeout_ms=timeout_ms,
                )
            except SandboxError:
                loss = float(meta.graph_n_max + meta.clique_size)
            except Exception:
                loss = float(meta.graph_n_max + meta.clique_size)
            else:
                adjacency = instance.get("adjacency")
                if adjacency is None:
                    loss = float(meta.graph_n_max + meta.clique_size)
                else:
                    candidate_nodes = result if isinstance(result, list) else []
                    node_data = instance.get("node_data") or []
                    try:
                        loss = self.constraint.loss(candidate_nodes, node_data, adjacency)
                    except Exception:
                        loss = float(meta.graph_n_max + meta.clique_size)

            total_loss += loss
            if loss == 0.0:
                zero_loss_count += 1

        avg_loss = total_loss / float(total_tests)
        fitness = 1.0 / (1.0 + avg_loss)
        return PythonicFitnessResult(
            fitness=fitness,
            tests_run=total_tests,
            tests_passed=zero_loss_count,
            avg_loss=avg_loss,
        )


__all__ = [
    "PythonicFitnessEvaluator",
    "PlantedPythonicFitnessEvaluator",
    "PythonicFitnessResult",
    "GraphLossFitnessEvaluator",
    "GenomeGraphLossEvaluator",
]

