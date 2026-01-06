"""Demo: Pythonic Task & Solver Schemaons end-to-end.

This script exercises the Pythonic Schemaon presets:

- Uses `TaskSchemaon` to (optionally) generate a TaskSpec, but for
  determinism here we start from a hand-written TaskSpec.
- Uses `create_pythonic_solver_schemaon` to obtain a Schemaon that
  generates solver code for the TaskSpec.
- Runs the generated solver code through the pythonic sandbox /
  property-based harness and reports results.
"""

from __future__ import annotations

from biomimicry.pythonic.schemaons import TaskSchemaon, create_pythonic_solver_schemaon
from biomimicry.pythonic.tasks import (
    TaskSpec,
    VerificationOracle,
    check_solution,
    generate_tests_from_task,
)


def build_sort_task() -> TaskSpec:
    oracle = VerificationOracle(
        type="python_lambda",
        python_lambda="lambda result, inp: isinstance(result, list) and sorted(inp) == result",
    )
    return TaskSpec(
        task_id="schemaon_demo_sort",
        description="Sort a list of integers in non-decreasing order.",
        input_shape={
            "type": "List[int]",
            "min_size": 0,
            "max_size": 20,
            "min_value": -10,
            "max_value": 10,
        },
        output_shape={"type": "List[int]"},
        verification_oracle=oracle,
        examples=[
            {"input": [3, 1, 2], "output": [1, 2, 3]},
        ],
    )


def main() -> None:
    print("== Pythonic Schemaon demo ==")

    # For reproducibility, start from a fixed TaskSpec rather than
    # asking TaskSchemaon to generate one.
    task = build_sort_task()
    print("Task description:", task.description)
    print()

    # Create solver Schemaon preset and invoke it with the TaskSpec.
    solver_schemaon = create_pythonic_solver_schemaon()
    raw_solver = solver_schemaon.process(task.to_dict())

    function_name = raw_solver.get("function_name")
    function_code = raw_solver.get("function_code") or ""
    print("Schemaon-generated function_name:", function_name)
    print("Schemaon-generated function_code:\n")
    print(function_code)
    print("\nRunning property-based tests via pythonic harness...\n")

    tests = generate_tests_from_task(task, num_tests=10)
    passed = 0
    for idx, t in enumerate(tests, start=1):
        ok = check_solution(function_code, t, timeout_ms=1000)
        if ok:
            passed += 1
        print(f"Test {idx:02d}: input={t.input!r} -> {'PASS' if ok else 'FAIL'}")

    print()
    print(f"Summary: {passed}/{len(tests)} tests passed.")


if __name__ == "__main__":
    main()

