"""LLM-driven evolution helpers for graph constraints via CFG tools.

This module provides a small, opinionated wrapper that:

- Uses the graph constraint CFG (`GRAPH_CONSTRAINT_GRAMMAR_LARK`).
- Calls the `openai_response_of_cfg.sh` helper to obtain a
  grammar-constrained string from the OpenAI Responses API.
- Parses the result back into a `GraphConstraint` AST.

It is intentionally narrow in scope: it does NOT manage ecosystems or
Schemaons directly; it only focuses on evolving individual
`GraphConstraint` instances.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Tuple

from ..llm_backend import REPO_ROOT, OPENAI_SCHEMA_DIR, LLMBackendError
from .graph_constraints import (
    GRAPH_CONSTRAINT_GRAMMAR_LARK,
    GraphConstraint,
    AndNode,
    OrNode,
    NotNode,
    PredicateNode,
    GraphPredicate,
    parse_graph_constraint,
)


_GRAMMAR_FILE = OPENAI_SCHEMA_DIR / "graph_constraints.lark"
_CFG_SCRIPT = OPENAI_SCHEMA_DIR / "openai_response_of_cfg.sh"


def _ensure_grammar_file() -> Path:
    """Write the graph constraint grammar to a reusable .lark file if needed."""

    if not _GRAMMAR_FILE.exists():
        _GRAMMAR_FILE.write_text(GRAPH_CONSTRAINT_GRAMMAR_LARK, encoding="utf-8")
    return _GRAMMAR_FILE


def graph_constraint_to_string(constraint: GraphConstraint) -> str:
    """Serialize a `GraphConstraint` back into a grammar-conforming string.

    This provides a canonical-ish textual form that:
    - Round-trips through `parse_graph_constraint` for simple formulas.
    - Keeps parentheses conservative to avoid precedence ambiguities.
    """

    def _pred_to_str(pred: GraphPredicate) -> str:
        if pred.name in ("connected", "acyclic", "bipartite"):
            return pred.name
        if pred.name == "clique_size_ge":
            return f"clique_size >= {int(pred.param or 0)}"
        if pred.name == "independent_set_size_ge":
            return f"independent_set_size >= {int(pred.param or 0)}"
        if pred.name == "path_length_ge":
            return f"path_length >= {int(pred.param or 0)}"
        if pred.name == "max_degree_lt":
            return f"max_degree < {int(pred.param or 0)}"
        if pred.name == "component_count_eq":
            return f"component_count == {int(pred.param or 0)}"
        if pred.name == "all_nodes_weight_ge":
            return f"all_nodes_weight >= {int(pred.param or 0)}"
        if pred.name == "clique_same_color":
            return "clique_same_color"
        raise ValueError(f"Unknown predicate name: {pred.name!r}")

    def _to_str(node: GraphConstraint) -> str:
        if isinstance(node, PredicateNode):
            return _pred_to_str(node.predicate)
        if isinstance(node, AndNode):
            return f"{_maybe_paren(node.left)} and {_maybe_paren(node.right)}"
        if isinstance(node, OrNode):
            return f"{_maybe_paren(node.left)} or {_maybe_paren(node.right)}"
        if isinstance(node, NotNode):
            inner = _maybe_paren(node.inner)
            return f"not {inner}"
        raise TypeError(f"Unexpected GraphConstraint subtype: {type(node)!r}")

    def _maybe_paren(node: GraphConstraint) -> str:
        if isinstance(node, PredicateNode):
            return _to_str(node)
        # For composite nodes, always parenthesize conservatively.
        return f"({_to_str(node)})"

    return _to_str(constraint)


def evolve_graph_constraint_via_cfg(
    base: GraphConstraint,
    *,
    instruction: str = (
        "Propose a single, slightly harder graph certificate constraint for a "
        "planted clique task, staying within the same general family. Prefer "
        "constraints that CONJOIN (AND) additional meaningful predicates over "
        "the existing behaviour, rather than adding many disjunctive (OR) "
        "branches that leave an easy way out. When you use OR, keep it local "
        "inside a larger AND so that the overall constraint remains at least "
        "as strong as before. When appropriate, consider using attribute-based "
        "predicates like `all_nodes_weight >= k` or `clique_same_color` to "
        "constrain node metadata in addition to pure topology. Do not mention "
        "the current constraint; only emit the new constraint."
    ),
    model: str | None = None,
) -> Tuple[str, GraphConstraint]:
    """Use the CFG tool and OpenAI to propose a mutated graph constraint.

    Parameters
    ----------
    base:
        The starting `GraphConstraint` to mutate.
    instruction:
        Natural-language guidance for how to mutate the constraint.
    model:
        Currently unused; the underlying shell helper selects its own default
        model, but this parameter is reserved for future extension.

    Returns
    -------
    (raw_str, mutated_constraint)
        The raw string emitted by the model and its parsed `GraphConstraint`.

    Raises
    ------
    LLMBackendError
        If the shell helper fails or returns an empty string.
    """

    _ = model  # reserved for future use

    if not _CFG_SCRIPT.is_file():
        raise LLMBackendError(
            f"CFG helper script not found at {_CFG_SCRIPT!s}; "
            "ensure openai_response_of_cfg.sh is present."
        )

    grammar_path = _ensure_grammar_file()
    base_str = graph_constraint_to_string(base)

    message = (
        "You are mutating a graph certificate constraint for a planted clique task.\n\n"
        f"CURRENT CONSTRAINT:\n{base_str}\n\n"
        "INSTRUCTION:\n"
        f"{instruction}\n\n"
        "You MUST call the cfg_grammar tool and emit exactly one new constraint "
        "string that obeys the grammar. Do not include explanations."
    )

    cmd = [
        str(_CFG_SCRIPT),
        "--grammar-file",
        str(grammar_path),
        "--syntax",
        "lark",
        "--message",
        message,
    ]

    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )

    if proc.returncode != 0:
        raise LLMBackendError(
            f"openai_response_of_cfg.sh failed (rc={proc.returncode}).\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )

    raw = (proc.stdout or "").strip()
    if not raw:
        raise LLMBackendError("CFG helper returned empty output.")

    mutated = parse_graph_constraint(raw)
    return raw, mutated


__all__ = [
    "graph_constraint_to_string",
    "evolve_graph_constraint_via_cfg",
]

