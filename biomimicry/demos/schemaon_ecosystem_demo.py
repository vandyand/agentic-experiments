"""SchemaonEcosystem single-tick demo (Phase 4.1).

This demo:
- Reuses the code-pipeline Schemaons (parse_code, assess_complexity, propose_refactor).
- Defines two simple Tasks (easy vs. more complex function).
- Builds a `SchemaonEcosystem`, runs one `tick()`, and prints the fitness matrix.
"""

from __future__ import annotations

import json
from typing import Any, Dict

from biomimicry.demos.schemaon_code_pipeline_demo import build_network
from biomimicry.schemaon_ecosystem import SchemaonEcosystem, Task


def run_demo() -> None:
    # Reuse the existing network's Schemaons as the agent population.
    net = build_network()

    eco = SchemaonEcosystem(
        schemaons=dict(net.schemaons),
        tasks={},
    )

    code_snippet_easy = """
def add(a: int, b: int) -> int:
    \"\"\"Add two integers.\"\"\"
    return a + b
"""
    code_snippet_harder = """
def fib(n: int) -> int:
    \"\"\"Compute the nth Fibonacci number recursively.\"\"\"
    if n <= 1:
        return n
    return fib(n - 1) + fib(n - 2)
"""

    eco.tasks["task_easy"] = Task(
        id="task_easy",
        input_template={"code_snippet": code_snippet_easy, "language": "python"},
        description="Simple add function.",
    )
    eco.tasks["task_hard"] = Task(
        id="task_hard",
        input_template={"code_snippet": code_snippet_harder, "language": "python"},
        description="Recursive Fibonacci function.",
    )

    print("=== SchemaonEcosystem Single Tick + Evolution Demo ===")
    record = eco.tick()
    print("Initial generation record:")
    print(json.dumps(record, indent=2, ensure_ascii=False))

    # Show prompts before evolution for reference.
    print("\nSchemaon prompts before evolution:")
    for sid, s in eco.schemaons.items():
        print(f"- {sid} prompt:\n{s.system_prompt}\n")

    evo = eco.evolve_once()
    print("\nEvolution event:")
    print(json.dumps(evo, indent=2, ensure_ascii=False))

    # Show prompts after evolution to highlight LLM-based mutations/crossovers.
    print("\nSchemaon prompts after evolution:")
    for sid, s in eco.schemaons.items():
        print(f"- {sid} prompt:\n{s.system_prompt}\n")



def main() -> None:
    run_demo()


if __name__ == "__main__":
    main()

