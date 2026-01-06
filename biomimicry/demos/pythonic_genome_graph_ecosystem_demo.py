"""Demo: Evolutionary loop on planted graph clique tasks with Pythonic constraint genomes.

This demo is a sibling of `pythonic_graph_ecosystem_demo`, but instead of
using the Lark-based graph constraint language it represents the task
constraint as a Python loss function (`ConstraintGenome`). The genome
itself is evolved by the LLM between generations.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional

from biomimicry import ROOT
from biomimicry.evolution import mutate_prompt
from biomimicry.pythonic import (
    GenomeGraphLossEvaluator,
    create_pythonic_solver_schemaon,
)
from biomimicry.pythonic.planted_tasks import PlantedTaskSpec, create_planted_graph_clique_task
from biomimicry.pythonic.constraint_genomes import ConstraintGenome, compile_constraint_genome
from biomimicry.pythonic.constraint_mutation import mutate_constraint
from biomimicry.pythonic.graphs import NodeSchema
from biomimicry.schemaon import Schemaon
from biomimicry.schemaon_memory import CapabilitySchemaon, MemoryCapability, add_exemplar_if_good


@dataclass
class SolverState:
    """Track a capability-host Schemaon and its last-known fitness."""

    schemaon: CapabilitySchemaon
    memory: MemoryCapability
    fitness: float = 0.0


def _seed_constraint_genome() -> ConstraintGenome:
    """Return a simple seed genome that encodes a clique-with-attributes loss."""

    code = """
def evaluate_loss(nodes, node_data, adj):
    \"\"\"Loss function for a planted clique with simple attribute constraints.

    Semantics:
    - Enforce that `nodes` form a clique; missing edges incur a large penalty.
    - Encourage all node weights (if present) to be >= 3.
    - Encourage all node colours (if present) to be identical.
    \"\"\"
    if not nodes:
        return 10.0

    # Topological penalty: missing edges in the induced subgraph.
    missing = 0
    k = len(nodes)
    for i in range(k):
        u = nodes[i]
        for j in range(i + 1, k):
            v = nodes[j]
            try:
                if not adj[u][v]:
                    missing += 1
            except Exception:
                missing += 1
    if missing > 0:
        return float(100 * missing)

    loss = 0.0
    # Attribute penalty: weights too small.
    weights = []
    colors = []
    for idx in nodes:
        meta = node_data[idx] if 0 <= idx < len(node_data) else {}
        w = meta.get("weight", 0)
        try:
            w_val = float(w)
        except Exception:
            w_val = 0.0
        if w_val < 3.0:
            loss += (3.0 - w_val)
        weights.append(w_val)
        colors.append(meta.get("color"))

    # Attribute penalty: colour disagreement.
    colors_set = set(c for c in colors if c is not None)
    if len(colors_set) > 1:
        loss += 5.0 * (len(colors_set) - 1)

    return float(loss)
"""
    return compile_constraint_genome("seed_clique_with_attributes", code)


def _baseline_attribute_aware_solver(node_schema: NodeSchema | None = None) -> str:
    """Return a baseline solver that inspects node attributes when available.

    This solver:
    - Enforces the clique property over adjacency.
    - When `node_data` is present with a numeric `weight` field, prefers
      heavier nodes by ordering candidates by descending weight.
    - When a `color` field is present, it prefers candidates that share
      the same colour as the current clique (to better satisfy simple
      homogeneity predicates).
    """

    return """def solve(input_data):
    adj = input_data.get('adjacency')
    k = input_data.get('k')
    if adj is None or k is None:
        return []
    n = len(adj)
    if not isinstance(k, int) or k <= 0 or k > n:
        return []

    node_data = input_data.get('node_data') or []

    # Helper to get a numeric weight for ordering; defaults to degree if absent.
    def node_weight(i):
        if 0 <= i < len(node_data):
            meta = node_data[i] or {}
            w = meta.get('weight')
            try:
                return float(w)
            except Exception:
                pass
        # Fallback: degree in adjacency.
        try:
            return float(sum(1 for v in adj[i] if v))
        except Exception:
            return 0.0

    # Helper to get colour (if present).
    def node_color(i):
        if 0 <= i < len(node_data):
            meta = node_data[i] or {}
            return meta.get('color')
        return None

    # Candidate order: heavier nodes first.
    order = list(range(n))
    order.sort(key=node_weight, reverse=True)

    def is_clique_with(v, clique):
        for u in clique:
            try:
                if not adj[u][v]:
                    return False
            except Exception:
                return False
        return True

    def backtrack(start_idx, clique):
        if len(clique) == k:
            return list(clique)
        if start_idx >= len(order):
            return None
        # Derive target colour from current clique if any.
        target_color = None
        for u in clique:
            c = node_color(u)
            if c is not None:
                target_color = c
                break
        for idx in range(start_idx, len(order)):
            v = order[idx]
            if not is_clique_with(v, clique):
                continue
            # If we have a target colour, prefer nodes that match it.
            if target_color is not None:
                c = node_color(v)
                if c is not None and c != target_color:
                    continue
            clique.append(v)
            res = backtrack(idx + 1, clique)
            if res is not None:
                return res
            clique.pop()
        return None

    res = backtrack(0, [])
    return res if res is not None else []"""


def run_generation(
    solvers: Dict[str, SolverState],
    task: PlantedTaskSpec,
    evaluator: GenomeGraphLossEvaluator,
    num_tests: int,
    timeout_ms: int,
) -> tuple[Dict[str, float], Dict[str, Optional[float]]]:
    """Evaluate all solvers on the planted graph task under the current genome."""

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
                avg_loss_str = f"{avg_loss:.3f}" if isinstance(avg_loss, (int, float)) else "nan"
                print(
                    f"      -> fitness={score:.3f}, "
                    f"avg_loss={avg_loss_str}, "
                    f"zero_loss={result.tests_passed}/{result.tests_run}",
                    flush=True,
                )

                # Add exemplars for good performance.
                add_exemplar_if_good(
                    state.memory,
                    task_id=task.public_task.task_id,
                    description=task.public_task.description,
                    constraint=evaluator.constraint.name,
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

    target_population_size = max(1, int(target_population_size))

    ranked = sorted(solvers.items(), key=lambda kv: kv[1].fitness)
    keep_n = max(1, (len(ranked) + 1) // 2)
    keep_ids = {sid for sid, _ in ranked[-keep_n:]}

    survivors: Dict[str, SolverState] = {
        sid: state for sid, state in solvers.items() if sid in keep_ids
    }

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
        description="Planted graph clique ecosystem demo with Pythonic constraint genomes."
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

    print("== Pythonic Genome Graph Ecosystem demo (planted clique, loss-based) ==")

    # Initial planted task (still uses the traditional planter).
    planted_task: PlantedTaskSpec = create_planted_graph_clique_task(
        task_id="planted_graph_clique_genome",
        difficulty=args.difficulty,
    )
    meta = planted_task.planting_meta
    print("Planted task:", planted_task.public_task.task_id)
    print("Difficulty:", meta.difficulty)
    print("Description:", planted_task.public_task.description)
    print("Planting meta:", meta)
    print(
        "Note: graph instances include per-node attributes via "
        "`node_schema` and `node_data` (e.g. weight/color); solvers may "
        "use these attributes in addition to the adjacency matrix.",
        flush=True,
    )

    # Infer a NodeSchema from a single sampled instance so we can inform
    # the constraint mutator about available attributes.
    example_instance = planted_task.generate_test_case().input
    node_schema_dict = example_instance.get("node_schema") or {"name": "Unknown", "fields": {}}

    node_schema = NodeSchema(
        name=str(node_schema_dict.get("name", "Unknown")),
        fields=dict(node_schema_dict.get("fields", {})),
    )

    # Seed constraint genome and evaluator.
    constraint = _seed_constraint_genome()
    evaluator = GenomeGraphLossEvaluator(constraint)

    # Prepare timestamped log file for offline analysis.
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_dir = ROOT / "runs" / "schemaons" / "pythonic_genome_graph_ecosystem" / run_id
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "log.jsonl"

    # Seed initial solver Schemaons.
    solvers: Dict[str, SolverState] = {}
    num_solvers = max(1, args.num_solvers)
    baseline_code = _baseline_attribute_aware_solver(node_schema)
    for i in range(num_solvers):
        sid = f"solver_{i}" if i > 0 else "solver_base"
        base_schemaon = create_pythonic_solver_schemaon(schemaon_id=sid)
        memory_cap = MemoryCapability(max_exemplars=7, role_hint="graph tasks")
        # Seed each solver with a baseline attribute-aware exemplar so
        # that the population has an existence proof for using
        # `node_data` effectively.
        memory_cap.exemplars.append(
            {
                "task_id": "baseline_graph_clique_with_attributes",
                "description": (
                    "Find a clique of size k in an undirected graph, using node "
                    "attributes (weights/colours) to prioritise promising nodes."
                ),
                "constraint": constraint.name,
                "code": baseline_code,
            }
        )
        wrapped = CapabilitySchemaon(inner=base_schemaon, capabilities=[memory_cap])
        solvers[sid] = SolverState(schemaon=wrapped, memory=memory_cap, fitness=0.0)

    for gen in range(args.generations):
        print(f"\n--- Generation {gen} ---", flush=True)
        print(f"Current constraint genome: {constraint.name}", flush=True)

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
            "constraint_name": constraint.name,
            "constraint_code": constraint.serialized_code,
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

        # Evolve the constraint genome itself, conditioning mutation on how
        # well the current solver population is performing.
        try:
            new_constraint = mutate_constraint(constraint, node_schema, avg_fitness=avg_fitness)
            if new_constraint is constraint:
                print("Constraint genome unchanged this generation.", flush=True)
            else:
                constraint = new_constraint
                evaluator.constraint = constraint
                print(f"Updated constraint genome: {constraint.name}", flush=True)
        except Exception as e:
            print(f"Constraint genome mutation error (keeping current genome): {e!r}")


if __name__ == "__main__":
    main()

