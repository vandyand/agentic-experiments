"""Pythonic layer for constraint-verified code solvers.

This subpackage provides:

- Task and oracle specifications for "structured openness" computational tasks.
- A restricted Python execution sandbox for candidate solver code.
- Helper utilities for generating and validating solver functions via LLMs.
- Planted certifier tasks and fitness evaluators.
- Graph constraint language and AST for planted graph problems.

It is designed to integrate with the Schemaon and SchemaonEcosystem
abstractions in the rest of the biomimicry package.
"""

from __future__ import annotations

from .tasks import TaskSpec, VerificationOracle, TestCase
from .tasks_lite import TaskSpecLite
from .sandbox import SandboxError, run_solver_with_timeout
from .solvers import SolverGenerationResult, generate_solver_code
from .planted_tasks import (
    Domain,
    Family,
    Difficulty,
    PlantingMeta,
    PlantedTaskSpec,
    subset_sum_oracle_lambda,
    graph_clique_oracle_lambda,
    grid_row_sum_oracle_lambda,
    create_planted_subset_sum_task,
    create_planted_graph_clique_task,
    create_planted_grid_row_sum_task,
)
from .planted_tasks_lite import PlantedCertifierSpecLite
from .fitness import (
    PythonicFitnessResult,
    PythonicFitnessEvaluator,
    PlantedPythonicFitnessEvaluator,
    GraphLossFitnessEvaluator,
    GenomeGraphLossEvaluator,
)
from .ecosystem import PythonicEcosystem
from .schemaons import (
    TaskSchemaon,
    PlantedTaskSchemaon,
    GraphPlantedTaskSchemaon,
    create_pythonic_solver_schemaon,
)
from .graph_constraints import (
    GRAPH_CONSTRAINT_GRAMMAR_LARK,
    parse_graph_constraint,
    GraphPredicate,
    GraphConstraint,
    PredicateNode,
    AndNode,
    OrNode,
    NotNode,
    make_clique_constraint,
    make_connected_and_clique_constraint,
)
from .graph_cfg_tool import GRAPH_CONSTRAINT_TOOL_NAME, build_graph_constraint_tool
from .graph_constraint_evolution import (
    graph_constraint_to_string,
    evolve_graph_constraint_via_cfg,
)

__all__ = [
    "TaskSpec",
    "VerificationOracle",
    "TestCase",
    "TaskSpecLite",
    "SandboxError",
    "run_solver_with_timeout",
    "SolverGenerationResult",
    "generate_solver_code",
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
    "PlantedCertifierSpecLite",
    "PythonicFitnessResult",
    "PythonicFitnessEvaluator",
    "PlantedPythonicFitnessEvaluator",
    "GraphLossFitnessEvaluator",
    "GenomeGraphLossEvaluator",
    "PythonicEcosystem",
    "TaskSchemaon",
    "PlantedTaskSchemaon",
    "GraphPlantedTaskSchemaon",
    "create_pythonic_solver_schemaon",
    "GRAPH_CONSTRAINT_GRAMMAR_LARK",
    "parse_graph_constraint",
    "GraphPredicate",
    "GraphConstraint",
    "PredicateNode",
    "AndNode",
    "OrNode",
    "NotNode",
    "make_clique_constraint",
    "make_connected_and_clique_constraint",
    "GRAPH_CONSTRAINT_TOOL_NAME",
    "build_graph_constraint_tool",
    "graph_constraint_to_string",
    "evolve_graph_constraint_via_cfg",
]


