"""Planted certifier tasks for the pythonic layer.

This module implements the core data models and utilities for the
\"tester–planter\" engine described in the roadmap and tester-planter
design notes.

The central idea is a *planted certifier problem*:

- We generate a hidden solution Y first.
- We construct an input instance X that hides Y among distractors.
- We expose only X (and perhaps some parameters) to solvers.
- We verify candidate solutions with a cheap, constraint-only oracle
  C(X, candidate) -> bool that does *not* depend on knowing Y.

This gives:
- Guaranteed existence of at least one solution (because we planted it).
- Cheap verification relative to potentially hard search for Y.
- A clean separation between public `TaskSpec` and hidden planting meta.
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Dict, List, Literal, Optional

from .tasks import TaskSpec, VerificationOracle, TestCase
from .graph_constraints import (
    GraphConstraint,
    GraphPredicate,
    PredicateNode,
    AndNode,
    make_connected_and_clique_constraint,
    infer_min_weight,
    requires_clique_same_color,
)
from .graphs import NodeSchema


Domain = Literal["sequence", "graph", "grid", "set"]
Family = Literal["subset_sum", "graph_clique", "grid_row_sum"]
Difficulty = Literal["easy", "medium", "hard"]


@dataclass
class PlantingMeta:
    """Hidden metadata describing how a planted task instance is generated.

    For now we focus on:
    - `subset_sum` over integer sequences,
    - `graph_clique` over simple undirected graphs, and
    - `grid_row_sum` over 2D integer grids with row-sum constraints.
    The fields are generic enough that we can extend them later or add
    family-specific subclasses if needed.
    """

    domain: Domain
    family: Family
    difficulty: Difficulty

    # Sequence / subset-sum specific knobs.
    n_min: int = 5
    n_max: int = 20
    value_min: int = 1
    value_max: int = 50
    subset_size_min: int = 2
    subset_size_max: int = 5

    # Graph / clique-specific knobs.
    graph_n_min: int = 5
    graph_n_max: int = 15
    clique_size: int = 3
    edge_prob: float = 0.3  # probability for non-clique edges

    # Optional graph constraint (internal predicate genome).
    # For non-graph families this remains None.
    graph_constraint: Optional[GraphConstraint] = None

    # Grid / row-sum-specific knobs.
    grid_rows_min: int = 3
    grid_rows_max: int = 6
    grid_cols_min: int = 3
    grid_cols_max: int = 6
    target_sum_min: int = 5
    target_sum_max: int = 20


@dataclass
class PlantedTaskSpec:
    """A planted certifier task plus its hidden planting metadata.

    - `public_task` is a regular TaskSpec that solvers see.
    - `planting_meta` describes how to sample concrete instances for
       property-based tests in a way that guarantees at least one
       satisfying solution exists.
    """

    public_task: TaskSpec
    planting_meta: PlantingMeta

    def generate_test_case(self) -> TestCase:
        """Sample a single planted instance as a TestCase.

        For supported families, instances are:

        - `subset_sum`:
          input: {"numbers": List[int], "target": int}
          candidate result: List[int] (a subset of `numbers`)
          oracle: verifies that `result` is a subset of `numbers`
                  whose sum equals `target`.

        - `graph_clique`:
          input: {"adjacency": List[List[int]], "k": int}
          candidate result: List[int] (node indices forming a clique)
          oracle: verifies that `result` is a valid clique of size k.

        - `grid_row_sum`:
          input: {"rows": int, "cols": int, "target_sum": int}
          candidate result: List[List[int]] (grid of the same shape)
          oracle: verifies that each row sums to target_sum.
        """

        fam = self.planting_meta.family
        if fam == "subset_sum":
            input_instance = _sample_subset_sum_instance(self.planting_meta)
        elif fam == "graph_clique":
            input_instance = _sample_graph_clique_instance(self.planting_meta)
        elif fam == "grid_row_sum":
            input_instance = _sample_grid_row_sum_instance(self.planting_meta)
        else:  # pragma: no cover - future families
            raise ValueError(f"Unsupported planted family: {fam!r}")

        return TestCase(input=input_instance, oracle=self.public_task.verification_oracle)


def _sample_subset_sum_instance(meta: PlantingMeta) -> Dict[str, Any]:
    """Construct a planted subset-sum instance from planting meta.

    Generation recipe:
    - Sample list size n in [n_min, n_max].
    - Sample a hidden solution subset Y of size k in [subset_size_min, subset_size_max].
    - Sample values for Y and additional distractor values from [value_min, value_max].
    - Compute target = sum(Y).
    - Form X = shuffled(Y + distractors).

    The solver sees only X and target and must return a subset of X
    that sums to target; the oracle checks this property only.
    """

    n_min = max(1, meta.n_min)
    n_max = max(n_min, meta.n_max)
    n = random.randint(n_min, n_max)

    subset_min = max(1, meta.subset_size_min)
    subset_max = max(subset_min, min(meta.subset_size_max, n))
    k = random.randint(subset_min, subset_max)

    lo = int(meta.value_min)
    hi = int(meta.value_max)
    if lo > hi:
        lo, hi = hi, lo

    # Sample hidden solution values and distractors.
    solution_values = [random.randint(lo, hi) for _ in range(k)]
    remaining = max(0, n - k)
    distractors = [random.randint(lo, hi) for _ in range(remaining)]

    numbers = solution_values + distractors
    random.shuffle(numbers)

    target = sum(solution_values)

    return {"numbers": numbers, "target": target}


def _sample_graph_clique_instance(meta: PlantingMeta) -> Dict[str, Any]:
    """Construct a planted graph-clique instance from planting meta.

    Instance format:
    - adjacency: n x n matrix of 0/1 for an undirected graph without self-loops.
    - k: clique size.
    """

    n_min = max(3, meta.graph_n_min)
    n_max = max(n_min, meta.graph_n_max)
    n = random.randint(n_min, n_max)

    k = max(2, min(meta.clique_size, n))

    # Start with an empty adjacency matrix.
    adj = [[0 for _ in range(n)] for _ in range(n)]

    # Choose clique nodes and fully connect them.
    clique_nodes = random.sample(range(n), k)
    for i in range(k):
        for j in range(i + 1, k):
            u = clique_nodes[i]
            v = clique_nodes[j]
            adj[u][v] = 1
            adj[v][u] = 1

    # Add random edges elsewhere with probability edge_prob.
    p = max(0.0, min(1.0, float(meta.edge_prob)))
    for i in range(n):
        for j in range(i + 1, n):
            if adj[i][j] == 1:
                continue
            if random.random() < p:
                adj[i][j] = adj[j][i] = 1

    # Attach simple per-node attributes to prepare for attributed graph tasks.
    # For now we use a fixed schema with a small set of fields that can be
    #   - "weight": int in [1, 10]
    #   - "color": str in {"red", "blue", "green"}
    node_schema = NodeSchema(
        name="DefaultGraphNode",
        fields={
            "weight": "int",
            "color": "str",
        },
    )
    colors = ["red", "blue", "green"]
    node_data: List[Dict[str, Any]] = []
    for _ in range(n):
        node_data.append(
            {
                "weight": random.randint(1, 10),
                "color": random.choice(colors),
            }
        )

    # Adjust attributes on the planted clique nodes so that they are compatible
    # with simple attribute-aware predicates when present.
    if meta.graph_constraint is not None:
        w_min = infer_min_weight(meta.graph_constraint, default=None)
        if w_min is not None:
            for v in clique_nodes:
                meta_v = node_data[v]
                w = meta_v.get("weight", 0)
                if not isinstance(w, (int, float)) or w < w_min:
                    meta_v["weight"] = int(w_min)
        if requires_clique_same_color(meta.graph_constraint):
            # Force all clique nodes to share the same color value.
            base_color = node_data[clique_nodes[0]].get("color", random.choice(colors))
            for v in clique_nodes:
                node_data[v]["color"] = base_color

    # If a graph constraint is attached, assert that the planted clique
    # satisfies it. This keeps the planting process aligned with the
    # predicate genome without exposing the planted solution.
    if meta.graph_constraint is not None:
        if not meta.graph_constraint.evaluate_bool(adj, clique_nodes, node_data=node_data):
            raise RuntimeError(
                "Planted clique does not satisfy attached graph_constraint; "
                "check PlantingMeta parameters and constraint definition."
            )

    return {
        "adjacency": adj,
        "k": k,
        "node_schema": {
            "name": node_schema.name,
            "fields": node_schema.fields,
        },
        "node_data": node_data,
    }


def _sample_grid_row_sum_instance(meta: PlantingMeta) -> Dict[str, Any]:
    """Construct a planted grid row-sum instance from planting meta.

    Instance format:
    - rows: number of rows.
    - cols: number of columns.
    - target_sum: target sum for each row.

    We guarantee existence by constructing an internal planted solution
    grid (not exposed) with each row summing to target_sum.
    """

    rows = random.randint(max(1, meta.grid_rows_min), max(1, meta.grid_rows_max))
    cols = random.randint(max(1, meta.grid_cols_min), max(1, meta.grid_cols_max))
    t_min = max(1, meta.target_sum_min)
    t_max = max(t_min, meta.target_sum_max)
    target_sum = random.randint(t_min, t_max)

    # Construct a planted grid internally to guarantee at least one solution.
    # We don't expose it; the oracle only checks structural properties.
    for _ in range(rows):
        remaining = target_sum
        for c in range(cols):
            if c == cols - 1:
                x = remaining
            else:
                # Allocate a random non-negative portion of the remaining sum.
                max_here = remaining
                x = random.randint(0, max_here)
                remaining -= x
            # x would be stored in the planted grid; omitted in instance.

    return {"rows": rows, "cols": cols, "target_sum": target_sum}


def subset_sum_oracle_lambda() -> str:
    """Canonical constraint-only oracle for subset-sum planted tasks.

    The oracle expects:
    - result: List[int] representing a subset of inp['numbers'].
    - inp: {"numbers": List[int], "target": int}
    and checks only that:
    - result is a list of ints,
    - its sum equals inp['target'],
    - each element comes from inp['numbers'] (multiset membership is
      approximated by simple membership; this is acceptable for now).
    """

    return (
        "lambda result, inp: ("
        "isinstance(result, list) and "
        "all(isinstance(x, int) for x in result) and "
        "sum(result) == inp['target'] and "
        "all(x in inp['numbers'] for x in result)"
        ")"
    )


def graph_clique_oracle_lambda() -> str:
    """[DEPRECATED] Boolean oracle for graph-clique planted tasks.

    This oracle is kept for backwards compatibility with boolean
    evaluation pipelines, but **new graph tasks should prefer the
    loss-based evaluation path** implemented via `GraphConstraint`
    and `GraphLossFitnessEvaluator`.

    The oracle expects:
    - result: List[int] of node indices.
    - inp: {"adjacency": List[List[int]], "k": int}
    and checks only that:
    - result has length k,
    - node indices are in range and distinct,
    - all edges between nodes in result are present in adjacency.
    """

    return (
        "lambda result, inp: ("
        "isinstance(result, list) and "
        "all(isinstance(v, int) for v in result) and "
        "len(result) == inp['k'] and "
        "len(set(result)) == len(result) and "
        "all(0 <= v < len(inp['adjacency']) for v in result) and "
        "all(inp['adjacency'][u][v] == 1 for i, u in enumerate(result) "
        "for v in result[i+1:])"
        ")"
    )


def grid_row_sum_oracle_lambda() -> str:
    """Canonical constraint-only oracle for grid row-sum planted tasks.

    The oracle expects:
    - result: List[List[int]] representing the filled grid.
    - inp: {"rows": int, "cols": int, "target_sum": int}
    and checks only that:
    - result has the right shape,
    - all entries are integers,
    - each row sums to target_sum.
    """

    return (
        "lambda result, inp: ("
        "isinstance(result, list) and "
        "len(result) == inp['rows'] and "
        "all(isinstance(row, list) and len(row) == inp['cols'] for row in result) and "
        "all(all(isinstance(x, int) for x in row) for row in result) and "
        "all(sum(row) == inp['target_sum'] for row in result)"
        ")"
    )


def create_planted_subset_sum_task(
    *,
    task_id: str = "planted_subset_sum",
    difficulty: Difficulty = "easy",
) -> PlantedTaskSpec:
    """Factory for a planted subset-sum certifier task.

    This constructs both:
    - A `TaskSpec` describing the public problem.
    - A `PlantingMeta` describing how to generate planted instances.

    The difficulty level controls the default size / value ranges.
    """

    if difficulty == "easy":
        meta = PlantingMeta(
            domain="sequence",
            family="subset_sum",
            difficulty=difficulty,
            n_min=5,
            n_max=10,
            value_min=1,
            value_max=20,
            subset_size_min=2,
            subset_size_max=3,
        )
    elif difficulty == "medium":
        meta = PlantingMeta(
            domain="sequence",
            family="subset_sum",
            difficulty=difficulty,
            n_min=10,
            n_max=20,
            value_min=0,
            value_max=50,
            subset_size_min=3,
            subset_size_max=5,
        )
    else:  # "hard"
        meta = PlantingMeta(
            domain="sequence",
            family="subset_sum",
            difficulty=difficulty,
            n_min=20,
            n_max=40,
            value_min=0,
            value_max=100,
            subset_size_min=4,
            subset_size_max=7,
        )

    description = (
        "Given a list of integers and a target sum, return a subset of the "
        "integers whose sum equals the target. The subset may be in any order "
        "and does not need to be unique; any valid subset is accepted."
    )

    # We keep input_shape fairly lightweight here because planted instance
    # generation is controlled by PlantingMeta, not generic shape sampling.
    input_shape: Dict[str, Any] = {
        "type": "subset_sum_instance",
        "structure": "dict(numbers=List[int], target=int)",
    }
    output_shape: Dict[str, Any] = {"type": "List[int]"}

    # Constraint-only oracle: checks that result is a list of ints that forms
    # a subset of the input numbers and sums to the target.
    oracle = VerificationOracle(type="python_lambda", python_lambda=subset_sum_oracle_lambda())

    public_task = TaskSpec(
        task_id=task_id,
        description=description,
        input_shape=input_shape,
        output_shape=output_shape,
        verification_oracle=oracle,
        examples=[
            {
                "input": {"numbers": [3, 5, 7, 10], "target": 15},
                "output": [5, 10],
            },
            {
                "input": {"numbers": [1, 2, 4, 8], "target": 6},
                "output": [2, 4],
            },
        ],
    )

    return PlantedTaskSpec(public_task=public_task, planting_meta=meta)


def create_planted_graph_clique_task(
    *,
    task_id: str = "planted_graph_clique",
    difficulty: Difficulty = "easy",
) -> PlantedTaskSpec:
    """Factory for a planted graph-clique certifier task."""

    if difficulty == "easy":
        meta = PlantingMeta(
            domain="graph",
            family="graph_clique",
            difficulty=difficulty,
            graph_n_min=6,
            graph_n_max=10,
            clique_size=3,
            edge_prob=0.3,
        )
        base_constraint = make_connected_and_clique_constraint(meta.clique_size)
    elif difficulty == "medium":
        meta = PlantingMeta(
            domain="graph",
            family="graph_clique",
            difficulty=difficulty,
            graph_n_min=8,
            graph_n_max=14,
            clique_size=4,
            edge_prob=0.4,
        )
        base_constraint = make_connected_and_clique_constraint(meta.clique_size)
    else:  # "hard"
        meta = PlantingMeta(
            domain="graph",
            family="graph_clique",
            difficulty=difficulty,
            graph_n_min=10,
            graph_n_max=18,
            clique_size=5,
            edge_prob=0.5,
        )
        # For hard graphs, start with a more structured constraint that
        # already exercises attribute predicates:
        #   connected AND clique_size >= k AND all_nodes_weight >= 5 AND clique_same_color
        base = make_connected_and_clique_constraint(meta.clique_size)
        weight_pred = PredicateNode(
            GraphPredicate(name="all_nodes_weight_ge", param=5)
        )
        color_pred = PredicateNode(GraphPredicate(name="clique_same_color"))
        base_constraint = AndNode(AndNode(base, weight_pred), color_pred)

    meta.graph_constraint = base_constraint

    description = (
        "Given an undirected graph represented by an adjacency matrix and a "
        "target clique size k, return a list of node indices that form a "
        "clique of size k (every pair of nodes in the list is connected). "
        "Some instances also attach per-node attributes (via `node_schema` "
        "and `node_data`, e.g. weights/colours) that more advanced solvers "
        "may exploit. Any valid clique is accepted."
    )

    input_shape: Dict[str, Any] = {
        "type": "graph_clique_instance",
        "structure": "dict(adjacency=List[List[int]], k=int)",
    }
    output_shape: Dict[str, Any] = {"type": "List[int]"}

    oracle = VerificationOracle(type="python_lambda", python_lambda=graph_clique_oracle_lambda())

    public_task = TaskSpec(
        task_id=task_id,
        description=description,
        input_shape=input_shape,
        output_shape=output_shape,
        verification_oracle=oracle,
        examples=[
            {
                "input": {
                    "adjacency": [
                        [0, 1, 1],
                        [1, 0, 1],
                        [1, 1, 0],
                    ],
                    "k": 3,
                },
                "output": [0, 1, 2],
            }
        ],
    )

    return PlantedTaskSpec(public_task=public_task, planting_meta=meta)


def create_planted_grid_row_sum_task(
    *,
    task_id: str = "planted_grid_row_sum",
    difficulty: Difficulty = "easy",
) -> PlantedTaskSpec:
    """Factory for a planted grid row-sum certifier task."""

    if difficulty == "easy":
        meta = PlantingMeta(
            domain="grid",
            family="grid_row_sum",
            difficulty=difficulty,
            grid_rows_min=3,
            grid_rows_max=4,
            grid_cols_min=3,
            grid_cols_max=4,
            target_sum_min=5,
            target_sum_max=15,
        )
    elif difficulty == "medium":
        meta = PlantingMeta(
            domain="grid",
            family="grid_row_sum",
            difficulty=difficulty,
            grid_rows_min=4,
            grid_rows_max=6,
            grid_cols_min=4,
            grid_cols_max=6,
            target_sum_min=10,
            target_sum_max=25,
        )
    else:  # "hard"
        meta = PlantingMeta(
            domain="grid",
            family="grid_row_sum",
            difficulty=difficulty,
            grid_rows_min=5,
            grid_rows_max=7,
            grid_cols_min=5,
            grid_cols_max=7,
            target_sum_min=15,
            target_sum_max=35,
        )

    description = (
        "Given the dimensions of a grid (rows and cols) and a target_sum, "
        "produce a grid of non-negative integers such that each row's sum "
        "equals target_sum. Any grid satisfying these constraints is accepted."
    )

    input_shape: Dict[str, Any] = {
        "type": "grid_row_sum_instance",
        "structure": "dict(rows=int, cols=int, target_sum=int)",
    }
    output_shape: Dict[str, Any] = {"type": "matrix[int]"}

    oracle = VerificationOracle(type="python_lambda", python_lambda=grid_row_sum_oracle_lambda())

    public_task = TaskSpec(
        task_id=task_id,
        description=description,
        input_shape=input_shape,
        output_shape=output_shape,
        verification_oracle=oracle,
        examples=[
            {
                "input": {"rows": 2, "cols": 3, "target_sum": 5},
                "output": [[2, 1, 2], [0, 5, 0]],
            }
        ],
    )

    return PlantedTaskSpec(public_task=public_task, planting_meta=meta)


__all__ = [
    "Domain",
    "Family",
    "Difficulty",
    "PlantingMeta",
    "PlantedTaskSpec",
    "subset_sum_oracle_lambda",
    "graph_clique_oracle_lambda",
    "grid_row_sum_oracle_lambda",
    "create_planted_subset_sum_task",
    "create_planted_graph_clique_task",
    "create_planted_grid_row_sum_task",
]

