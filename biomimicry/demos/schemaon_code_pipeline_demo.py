"""Schemaon code pipeline demo.

Phase 2 demo for the Schemaon roadmap:

- Builds a linear `SchemaonNetwork`:
    parse_code -> assess_complexity -> propose_refactor
- Uses strict JSON Schemas from `schemas/biomimicry/` for each node.
- Runs a small Python function through the pipeline and prints the trace.
"""

from __future__ import annotations

import json
from typing import Any, Dict

from biomimicry import ROOT
from biomimicry.schemaon import Schemaon
from biomimicry.schemaon_network import SchemaonNetwork


def _load_schema(name: str) -> Dict[str, Any]:
    schema_path = ROOT / "schemas" / "biomimicry" / name
    with schema_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def build_network() -> SchemaonNetwork:
    parse_input = _load_schema("schemaon_parse_code_input.schema.json")
    parse_output = _load_schema("schemaon_parse_code_output.schema.json")
    assess_input = _load_schema("schemaon_assess_complexity_input.schema.json")
    assess_output = _load_schema("schemaon_assess_complexity_output.schema.json")
    refactor_input = _load_schema("schemaon_propose_refactor_input.schema.json")
    refactor_output = _load_schema("schemaon_propose_refactor_output.schema.json")

    parse_prompt = (
        "You are a precise code parser.\n"
        "Given a code snippet and its language, extract the primary function's "
        "name, parameters (name and type), and return type.\n"
        "Respond strictly as a JSON object that conforms to "
        "SchemaonParseCodeOutput."
    )
    assess_prompt = (
        "You are a code complexity analyzer.\n"
        "Given a function signature (name, parameters, return_type), rate its "
        "complexity on a 1–5 integer scale and explain why.\n"
        "Respond strictly as a JSON object that conforms to "
        "SchemaonAssessComplexityOutput."
    )
    refactor_prompt = (
        "You are a senior engineer considering refactoring.\n"
        "Given a complexity_score (1–5) and reasoning, decide whether the "
        "function should be refactored.\n"
        "If complexity_score >= 4, usually recommend refactoring; otherwise, "
        "only if the reasoning reveals hidden issues.\n"
        "Respond strictly as a JSON object that conforms to "
        "SchemaonProposeRefactorOutput."
    )

    parse_node = Schemaon(
        id="parse_code",
        input_schema=parse_input,
        system_prompt=parse_prompt,
        output_schema=parse_output,
    )
    assess_node = Schemaon(
        id="assess_complexity",
        input_schema=assess_input,
        system_prompt=assess_prompt,
        output_schema=assess_output,
    )
    refactor_node = Schemaon(
        id="propose_refactor",
        input_schema=refactor_input,
        system_prompt=refactor_prompt,
        output_schema=refactor_output,
    )

    net = SchemaonNetwork()
    net.add_schemaon(parse_node)
    net.add_schemaon(assess_node)
    net.add_schemaon(refactor_node)

    net.connect("parse_code", "assess_complexity")
    net.connect("assess_complexity", "propose_refactor")

    return net


def run_demo() -> None:
    net = build_network()

    code_snippet = """
def add(a: int, b: int) -> int:
    \"\"\"Add two integers.\"\"\"
    return a + b
"""
    input_data: Dict[str, Any] = {
        "code_snippet": code_snippet,
        "language": "python",
    }

    print("=== Schemaon Code Pipeline Demo ===")
    print("Input code snippet:")
    print(code_snippet)

    trace = net.run_tick(input_data=input_data, source_id="parse_code")
    print("\nTrace:")
    for step in trace:
        print(json.dumps(step, indent=2, ensure_ascii=False))


def main() -> None:
    run_demo()


if __name__ == "__main__":
    main()

