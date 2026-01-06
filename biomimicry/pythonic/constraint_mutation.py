"""LLM-driven mutation of Python-based constraint genomes.

This module provides a small wrapper around `OpenAIJSONClient` that
asks the model to emit a modified `evaluate_loss(nodes, node_data, adj)`
function, then compiles it into a `ConstraintGenome`.
"""

from __future__ import annotations

from typing import Dict, Any

from ..llm_backend import OpenAIJSONClient, LLMBackendError
from .constraint_genomes import ConstraintGenome, compile_constraint_genome
from .graphs import NodeSchema
from .graph_constraints import _make_clique_adjacency  # type: ignore[attr-defined]


_MUTATION_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "title": "ConstraintGenomeMutation",
    "additionalProperties": False,
    "properties": {
        "function_code": {
            "type": "string",
            "description": (
                "Python source code that defines a single function "
                "`evaluate_loss(nodes, node_data, adj) -> float`."
            ),
        }
    },
    "required": ["function_code"],
}


_client = OpenAIJSONClient()


def mutate_constraint(
    genome: ConstraintGenome,
    node_schema: NodeSchema,
    avg_fitness: float | None = None,
) -> ConstraintGenome:
    """Use the LLM to propose a mutated constraint genome.

    The mutation protocol is intentionally simple:
    - Provide the current `evaluate_loss` implementation and the node
      schema as context.
    - Ask the model to emit a *modified* `evaluate_loss` function that:
      * Remains satisfiable on at least one non-trivial clique with
        reasonable attribute values.
      * Is strictly harder in the sense of adding penalties or tightening
        thresholds.
      * Makes non-trivial use of node attributes when possible.
    - Compile the result into a `ConstraintGenome`.
    - Run a quick satisfiability sanity check on a canonical clique; if
      it fails, fall back to the original genome.
    """

    fields_desc = ", ".join(f"{name}: {typ}" for name, typ in node_schema.fields.items())

    if avg_fitness is None:
        perf_str = "Current solver performance is unknown."
        guidance_str = (
            "Without explicit performance feedback, you should generally make the "
            "constraint slightly harder by adding meaningful attribute-based penalties."
        )
    else:
        perf_str = f"Current average solver fitness this generation is {avg_fitness:.3f} (0.0–1.0)."
        if avg_fitness < 0.2:
            guidance_str = (
                "Solvers are struggling (very low fitness). You should either slightly relax or "
                "simplify the constraint while still keeping it non-trivial, for example by "
                "reducing extreme penalties or softening thresholds on attributes."
            )
        elif avg_fitness > 0.8:
            guidance_str = (
                "Solvers are performing very well (high fitness). You should make the constraint "
                "strictly harder by tightening attribute thresholds or adding new penalty terms "
                "that depend on node attributes."
            )
        else:
            guidance_str = (
                "Solvers are in a moderate regime. You may introduce modest new structure or "
                "refine attribute-based penalties without making the task impossible."
            )

    prompt = f"""
You are evolving a graph constraint for an evolutionary solver ecosystem.

The constraint is implemented as a Python loss function:

```python
{genome.serialized_code}
```

Semantics:
- Signature: evaluate_loss(nodes, node_data, adj) -> float
- nodes: list of integer node indices into `node_data` and `adj`
- node_data[i]: dict of attributes for node i
- adj: n x n 0/1 adjacency matrix (undirected graph)
- Return 0.0 when the constraint is perfectly satisfied.
- Return positive values to indicate violations; larger values mean
  worse violations.

Node schema:
- name: {node_schema.name}
- fields: {fields_desc}

{perf_str}

Guidance based on performance:
- {guidance_str}

Your goal is to produce a *modified* version of evaluate_loss that:
1. Remains satisfiable for some non-trivial clique (e.g. 4- or 5-node)
   on a graph whose node attributes are within reasonable ranges.
2. Adjusts difficulty in line with the guidance above (harder when
   solvers are doing very well, slightly simpler when they are doing
   very poorly), primarily via attribute-based terms.
3. Makes meaningful use of the available node attributes (e.g. weights,
   colours or other numeric fields), not just topology.
4. Is deterministic and reasonably fast for small graphs.

RESPONSE FORMAT (CRITICAL):
- Emit ONLY valid Python code for the function:

    def evaluate_loss(nodes, node_data, adj):
        ...

- Do not include any other top-level symbols.
- Comments are allowed but optional.
"""

    try:
        resp = _client.complete_json(schema=_MUTATION_SCHEMA, prompt=prompt)
    except LLMBackendError:
        return genome

    new_code = resp.get("function_code", "")
    if not isinstance(new_code, str) or "def evaluate_loss" not in new_code:
        return genome

    try:
        candidate = compile_constraint_genome(genome.name + "_mut", new_code)
    except Exception:
        return genome

    # Quick satisfiability sanity check on a canonical 5-clique with
    # "friendly" attributes that should make most reasonable constraints
    # satisfiable.
    k = 5
    adj = _make_clique_adjacency(k)
    nodes = list(range(k))
    friendly_node_data = [
        {
            field: (10 if "int" in field_type or field_type == "int" else "red")
            for field, field_type in node_schema.fields.items()
        }
        for _ in range(k)
    ]
    loss_val = candidate.loss(nodes, friendly_node_data, adj)
    if not (0.0 <= loss_val < 1e6):
        return genome

    return candidate


__all__ = ["mutate_constraint"]

