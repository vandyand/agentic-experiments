"""Pythonic-flavored Schemaon helpers (TaskSchemaon presets).

This module provides a small convenience wrapper around the core
`Schemaon` primitive for generating `TaskSpec` instances using the
vetted Pythonic TaskSpec JSON Schema.

NOTE: `TaskSchemaon` is now considered **legacy** for new experiments.
For open-ended, planted graph tasks the preferred path is:

- Use planted graph planners (e.g., `create_planted_graph_clique_task`)
  plus the graph CFG and loss-based fitness.
- Treat `TaskSchemaon` as a compatibility/demo tool for generic tasks.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Dict

from ..schemaon import Schemaon
from .tasks import TaskSpec, load_task_spec_schema
from .tasks_lite import TaskSpecLite, load_task_spec_lite_schema
from .planted_tasks import PlantingMeta, PlantedTaskSpec
from .planted_tasks_lite import (
    PlantedCertifierSpecLite,
    load_planted_certifier_spec_lite_schema,
)
from .solvers import load_solver_output_schema
from .graph_constraints import (
    make_connected_and_clique_constraint,
    infer_min_clique_size,
    is_constraint_satisfiable_for_clique,
    GraphConstraint,
    GraphPredicate,
    PredicateNode,
    AndNode,
)
from .graph_constraint_evolution import evolve_graph_constraint_via_cfg, graph_constraint_to_string


PYTHONIC_TASK_REQUEST_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "title": "PythonicTaskRequest",
    "additionalProperties": False,
    "properties": {
        "instruction": {
            "type": "string",
            "description": (
                "High-level natural language instruction describing the kind of task "
                "to generate (difficulty, domain, constraints, etc.)."
            ),
        }
    },
    "required": ["instruction"],
}


_DEFAULT_TASK_SYSTEM_PROMPT = (
    "You are a Task Schemaon in the pythonic layer.\n"
    "Your job is to generate open-ended computational problems that can be\n"
    "solved by Python functions and evaluated using a verification oracle.\n\n"
    "RESPONSE FORMAT:\n"
    "- You MUST respond with a JSON object that exactly follows the\n"
    "  PythonicTaskSpecLite schema (via the configured response_format).\n"
    "- Do NOT include any code solutions.\n\n"
    "ORACLE REQUIREMENTS (CRITICAL):\n"
    "- The python_lambda_oracle must be CONSTRAINT-ONLY.\n"
    "- It must check properties of correctness, not hard-code a specific\n"
    "  algorithm or reference solution.\n"
    "- It must be of the form: lambda result, inp: ...\n\n"
    "WRONG (reference solutions):\n"
    "- lambda result, inp: result == sorted(inp)\n"
    "- lambda result, inp: result == [1, 2, 3]\n\n"
    "CORRECT (constraint-only examples):\n"
    "- lambda result, inp: all(result[i] <= result[i+1] for i in range(len(result)-1))\n"
    "    and sorted(result) == sorted(inp)\n"
    "  # Checks that result is a sorted permutation of inp, without\n"
    "  # prescribing any particular sorting algorithm.\n"
    "- lambda result, inp: isinstance(result, list) and sum(result) == inp['target']\n"
    "    and all(x in inp['numbers'] for x in result)\n"
    "  # Checks that result is a subset with the right sum for a subset-sum task.\n\n"
    "EVOLUTIONARY SETTING (IMPORTANT):\n"
    "- These tasks will be used inside an evolutionary ecosystem where many\n"
    "  different solvers compete and co-evolve.\n"
    "- Prefer tasks that are NOT standard textbook problems with a single\n"
    "  well-known optimal algorithm (e.g. \"just\" sorting or a bare k-clique).\n"
    "- Instead, emphasise:\n"
    "  * Rich structure (multiple interacting constraints, attributes, or\n"
    "    objectives) that admit many partial solutions of differing quality.\n"
    "  * Problems where standard greedy/DFS/Dijkstra patterns can fail or be\n"
    "    suboptimal, encouraging more creative algorithmic strategies.\n"
    "  * Tasks where a continuous or multi-dimensional notion of quality can\n"
    "    be defined, so that solvers can receive informative partial credit\n"
    "    signals rather than only pass/fail.\n"
)

_DEFAULT_SOLVER_SYSTEM_PROMPT = (
    "You are an expert Python programmer.\n"
    "You will be given a task description, input/output shapes, and a "
    "python_lambda verification oracle that will be used to test your code.\n\n"
    "CRITICAL REQUIREMENTS:\n"
    "- You MUST return a JSON object following the PythonicSolverOutput schema.\n"
    "- `function_name` MUST be exactly 'solve'.\n"
    "- `function_code` MUST define a top-level function named `solve` that "
    "accepts a single argument `input_data` (the task input) and returns "
    "the computed result.\n"
    "- The code must be syntactically valid Python 3.\n"
    "- Avoid importing non-standard libraries; prefer built-ins and the "
    "standard library.\n\n"
    "INPUT STRUCTURE (IMPORTANT):\n"
    "- For graph tasks, the input will at minimum contain an adjacency\n"
    "  matrix (e.g. `input_data['adjacency']`) and any task-specific\n"
    "  parameters (e.g. `input_data['k']`).\n"
    "- Some graph tasks may also include **per-node attributes** via\n"
    "  `input_data['node_schema']` (a small JSON schema for node fields)\n"
    "  and `input_data['node_data']` (a list where `node_data[i]` holds\n"
    "  attributes for node i, such as weights or colours). In many of\n"
    "  these tasks, the hidden evaluation constraint depends critically\n"
    "  on these attributes (not just topology), so robust solvers SHOULD\n"
    "  inspect and use them when present (for filtering, scoring, or\n"
    "  prioritising nodes), while still remaining correct for inputs\n"
    "  that omit these fields.\n\n"
    "EVOLUTIONARY AND DIVERSITY REQUIREMENTS (IMPORTANT):\n"
    "- Your solutions will run in a population of many other solvers that\n"
    "  see the same tasks. The ecosystem explicitly penalises collapse to\n"
    "  a single trivial template across solvers.\n"
    "- Avoid simply emitting the most obvious textbook algorithm over and\n"
    "  over (for example, a minimal DFS/backtracking template for k-clique).\n"
    "- When possible, explore *different* algorithmic styles: heuristic or\n"
    "  greedy search, local improvement, randomized search, approximate\n"
    "  solutions that trade optimality for speed, or decompositions that\n"
    "  exploit structure in the input.\n"
    "- Two solvers that produce nearly-identical code may be treated as\n"
    "  redundant; diversity of approach is preferred even when both are\n"
    "  correct.\n"
)

_DEFAULT_PLANTED_TASK_SYSTEM_PROMPT = (
    "You are a Task Planter Schemaon in the pythonic layer.\n"
    "Your job is to describe *planted certifier problems* where a hidden\n"
    "solution is embedded in a randomly generated instance, and a\n"
    "constraint-only oracle C(instance, candidate) -> bool can verify\n"
    "candidate solutions.\n\n"
    "RESPONSE FORMAT:\n"
    "- You MUST respond with a JSON object that exactly follows the\n"
    "  PlantedCertifierSpecLite schema. Do NOT include any code solutions.\n\n"
    "CONSTRAINTS FOR THE ORACLE (CRITICAL):\n"
    "- python_lambda_oracle MUST be constraint-only: it must check a\n"
    "  property of the candidate, not compare against a hard-coded\n"
    "  reference solution or literal output.\n"
    "- It must be written as: lambda result, inp: ... where `inp` is the\n"
    "  planted instance and `result` is the candidate certificate.\n"
    "- Avoid patterns like `result == sorted(inp)` or comparing to\n"
    "  hard-coded expected answers.\n\n"
    "WRONG (reference solutions):\n"
    "- lambda result, inp: result == sorted(inp['numbers'])\n"
    "- lambda result, inp: result == inp['secret_solution']\n\n"
    "CORRECT (constraint-only for planted subset-sum):\n"
    "- lambda result, inp: (\n"
    "    isinstance(result, list)\n"
    "    and all(isinstance(x, int) for x in result)\n"
    "    and sum(result) == inp['target']\n"
    "    and all(x in inp['numbers'] for x in result)\n"
    "  )\n"
    "  # Checks that result is a subset of the input numbers whose sum\n"
    "  # equals the target, without using any hidden planted solution.\n\n"
    "EVOLUTIONARY DESIGN GOALS:\n"
    "- Design planting processes that *challenge* standard textbook\n"
    "  algorithms and encourage richer solver behaviour.\n"
    "- Good planted tasks often include:\n"
    "  * Inputs that contain many \"almost\"-solutions which can trap naive\n"
    "    search strategies or cause exponential blowups.\n"
    "  * Multiple interacting constraints (structural + numeric or\n"
    "    combinatorial) so that solvers must reason about trade-offs.\n"
    "  * A notion of continuous or stepwise improvement (e.g. better scores,\n"
    "    fewer constraint violations) instead of only exact success vs.\n"
    "    failure, so that evolution has a gradient to climb.\n"
)


@dataclass
class TaskSchemaon:
    """[LEGACY] Thin wrapper around a `Schemaon` that emits `TaskSpec` objects.

    New experiments should generally prefer planted graph planners and
    graph-specific Schemaons instead of this generic TaskSchemaon.
    """

    inner: Schemaon

    @classmethod
    def create(cls, schemaon_id: str = "pythonic_task_schemaon", system_prompt: str | None = None) -> "TaskSchemaon":
        """Instantiate a Schemaon configured to emit Pythonic TaskSpecs."""

        input_schema = PYTHONIC_TASK_REQUEST_SCHEMA
        output_schema = load_task_spec_lite_schema()
        sys_prompt = system_prompt or _DEFAULT_TASK_SYSTEM_PROMPT
        schemaon = Schemaon(
            id=schemaon_id,
            input_schema=input_schema,
            system_prompt=sys_prompt,
            output_schema=output_schema,
        )
        return cls(inner=schemaon)

    def generate_task(self, instruction: str) -> TaskSpec:
        """Generate a single TaskSpec from a natural-language instruction."""

        raw = self.inner.process({"instruction": instruction})
        lite = TaskSpecLite.from_dict(raw)
        return lite.to_task_spec()


@dataclass
class PlantedTaskSchemaon:
    """Wrapper around a `Schemaon` that emits `PlantedTaskSpec` objects.

    This is the LLM-facing entrypoint for the tester–planter engine.
    The inner Schemaon uses `PlantedCertifierSpecLite` as its output
    schema, and we convert that into a `PlantedTaskSpec` for runtime use.
    """

    inner: Schemaon

    @classmethod
    def create(
        cls,
        schemaon_id: str = "pythonic_planted_task_schemaon",
        system_prompt: str | None = None,
    ) -> "PlantedTaskSchemaon":
        """Instantiate a Schemaon configured to emit planted certifier tasks."""

        input_schema = PYTHONIC_TASK_REQUEST_SCHEMA
        output_schema = load_planted_certifier_spec_lite_schema()
        sys_prompt = system_prompt or _DEFAULT_PLANTED_TASK_SYSTEM_PROMPT
        schemaon = Schemaon(
            id=schemaon_id,
            input_schema=input_schema,
            system_prompt=sys_prompt,
            output_schema=output_schema,
        )
        return cls(inner=schemaon)

    def generate_planted_task(self, instruction: str) -> PlantedTaskSpec:
        """Generate a single PlantedTaskSpec from a natural-language instruction."""

        raw = self.inner.process({"instruction": instruction})
        lite = PlantedCertifierSpecLite.from_dict(raw)
        return lite.to_planted_task_spec()


@dataclass
class GraphPlantedTaskSchemaon:
    """Graph-only planted task planner using the CFG constraint tool.

    This is a lightweight, graph-specific planner that:
    - Starts from an existing planted graph task (e.g., graph_clique).
    - Uses the graph CFG + OpenAI tool to mutate the `GraphConstraint`
      attached to `PlantingMeta.graph_constraint`.
    - Returns a new `PlantedTaskSpec` with updated planting metadata.

    It does NOT use JSON-schema hydration directly; instead it relies on
    the `openai_response_of_cfg.sh` helper under `openai_json_schemas/`.
    """

    difficulty: str = "easy"

    @staticmethod
    def _ensure_attribute_predicates(constraint: GraphConstraint) -> GraphConstraint:
        """Ensure the constraint includes at least one simple attribute-based predicate.

        This acts as a safety net when the CFG mutator keeps proposing purely
        topological constraints (e.g. just `connected and clique_size >= k`).
        We deterministically conjoin:

        - all_nodes_weight >= 5
        - clique_same_color

        which are both supported by the planter and satisfiability checker.
        """

        attr_weight = PredicateNode(
            GraphPredicate(name="all_nodes_weight_ge", param=5)
        )
        attr_color = PredicateNode(GraphPredicate(name="clique_same_color"))
        return AndNode(AndNode(constraint, attr_weight), attr_color)

    def initial_task(self, task_id: str = "planted_graph_clique") -> PlantedTaskSpec:
        """Return an initial planted graph-clique task for this planner.

        We reuse the existing factory so that all shapes and meta defaults
        remain consistent; the attached `graph_constraint` serves as the
        initial predicate genome.
        """

        from .planted_tasks import create_planted_graph_clique_task

        return create_planted_graph_clique_task(task_id=task_id, difficulty=self.difficulty)

    def mutate_task(self, base: PlantedTaskSpec, instruction: str) -> PlantedTaskSpec:
        """Mutate the graph constraint for a planted graph task via CFG.

        Parameters
        ----------
        base:
            Existing `PlantedTaskSpec` with `planting_meta.domain == "graph"`.
        instruction:
            Natural-language guidance describing how to change the constraint
            (e.g., "slightly harder", "encourage sparse graphs", etc.).
        """

        if base.planting_meta.domain != "graph":
            raise ValueError(
                f"GraphPlantedTaskSchemaon only supports graph tasks; "
                f"got domain={base.planting_meta.domain!r}"
            )

        meta: PlantingMeta = base.planting_meta
        base_constraint = meta.graph_constraint or make_connected_and_clique_constraint(
            meta.clique_size
        )

        raw, mutated_llm = evolve_graph_constraint_via_cfg(
            base_constraint,
            instruction=instruction,
        )

        def _choose_k_for(constraint: GraphConstraint) -> int | None:
            """Pick a satisfiable clique size for a given constraint, or None."""

            min_k = infer_min_clique_size(constraint, default=meta.clique_size)
            search_upper = max(meta.graph_n_max, min_k + 5)

            for k in range(min_k, max(search_upper, min_k) + 1):
                if is_constraint_satisfiable_for_clique(constraint, k):
                    return k
            return None

        # First, try to use the constraint proposed by the CFG mutator.
        chosen_k = _choose_k_for(mutated_llm)
        effective_constraint = mutated_llm

        # If the LLM's proposal is unsatisfiable under planted-clique semantics,
        # fall back to a deterministic attribute-enriched variant of the base
        # constraint. This guarantees that some evolution still occurs even when
        # the CFG step gets stuck on impossible combinations.
        if chosen_k is None:
            enriched = self._ensure_attribute_predicates(base_constraint)
            chosen_k = _choose_k_for(enriched)
            if chosen_k is None:
                # As a final safety net, retain the original task unchanged.
                return base
            effective_constraint = enriched

        new_clique_size = chosen_k
        new_graph_n_min = max(meta.graph_n_min, new_clique_size)
        new_graph_n_max = max(meta.graph_n_max, new_graph_n_min)

        new_meta = replace(
            meta,
            graph_constraint=effective_constraint,
            clique_size=new_clique_size,
            graph_n_min=new_graph_n_min,
            graph_n_max=new_graph_n_max,
        )

        # Derive a new task_id and description but keep shapes/oracle the same.
        new_task_id = f"{base.public_task.task_id}_cfg"
        new_description = (
            base.public_task.description
            + " [graph constraint mutated via CFG: "
            + graph_constraint_to_string(mutated)
            + "]"
        )

        new_public_task = TaskSpec(
            task_id=new_task_id,
            description=new_description,
            input_shape=base.public_task.input_shape,
            output_shape=base.public_task.output_shape,
            verification_oracle=base.public_task.verification_oracle,
            examples=base.public_task.examples,
        )

        return PlantedTaskSpec(public_task=new_public_task, planting_meta=new_meta)


def create_pythonic_solver_schemaon(
    schemaon_id: str = "pythonic_solver_schemaon",
    system_prompt: str | None = None,
) -> Schemaon:
    """Create a Schemaon preset for generating Pythonic solver code.

    The resulting Schemaon:
    - Accepts a TaskSpec-shaped input (using the vetted TaskSpec schema).
    - Emits a PythonicSolverOutput-shaped JSON object (vetted solver schema).
    - Uses a solver-focused system prompt encouraging clean, testable code.
    """

    # For solver Schemaons we accept a flexible TaskSpec-shaped object as
    # input. The actual TaskSpec structure is enforced by our Python code,
    # so we use a permissive JSON Schema here to avoid overly strict
    # validation errors (e.g. around optional fields like `examples`).
    input_schema: Dict[str, Any] = {
        "type": "object",
        "additionalProperties": True,
        "description": "Pythonic TaskSpec-like object describing the problem to solve.",
    }
    output_schema = load_solver_output_schema()
    sys_prompt = system_prompt or _DEFAULT_SOLVER_SYSTEM_PROMPT
    return Schemaon(
        id=schemaon_id,
        input_schema=input_schema,
        system_prompt=sys_prompt,
        output_schema=output_schema,
    )


__all__ = [
    "TaskSchemaon",
    "PlantedTaskSchemaon",
    "GraphPlantedTaskSchemaon",
    "PYTHONIC_TASK_REQUEST_SCHEMA",
    "create_pythonic_solver_schemaon",
]

