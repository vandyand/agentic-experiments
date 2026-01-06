"""OpenAI CFG tool definition for graph constraint generation.

This module provides a small helper to build an OpenAI Responses API
`custom` tool that uses our graph constraint Lark grammar to constrain
model output. It does not make API calls itself; callers are expected to
wire this into their own `openai` client code, following the patterns in
`biomimicry/docs/openai-cfg.info`.
"""

from __future__ import annotations

from typing import Dict, Any

from .graph_constraints import GRAPH_CONSTRAINT_GRAMMAR_LARK


GRAPH_CONSTRAINT_TOOL_NAME = "graph_constraint_grammar"


def build_graph_constraint_tool(description: str | None = None) -> Dict[str, Any]:
    """Return an OpenAI `custom` tool definition for the graph CFG.

    Example usage with the official `openai` client (pseudo-code):

    ```python
    from openai import OpenAI
    from biomimicry.pythonic.graph_cfg_tool import build_graph_constraint_tool

    client = OpenAI()
    tool = build_graph_constraint_tool()

    resp = client.responses.create(
        model="gpt-5",
        input=\"\"\"Propose a non-trivial graph constraint that can serve
        as a certifier for a planted clique task.\"\"\",
        text={"format": {"type": "text"}},
        tools=[tool],
        parallel_tool_calls=False,
    )

    constraint_str = resp.output[1].input  # grammar-constrained string
    ```
    """

    return {
        "type": "custom",
        "name": GRAPH_CONSTRAINT_TOOL_NAME,
        "description": description
        or (
            "Emits graph constraint expressions using a dedicated Lark CFG. "
            "The output MUST conform to the grammar; it should define "
            "boolean combinations of predicates like 'connected', "
            "'clique_size >= k', 'max_degree < d', etc."
        ),
        "format": {
            "type": "grammar",
            "syntax": "lark",
            "definition": GRAPH_CONSTRAINT_GRAMMAR_LARK,
        },
    }


__all__ = ["GRAPH_CONSTRAINT_TOOL_NAME", "build_graph_constraint_tool"]

