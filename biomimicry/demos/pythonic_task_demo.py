"""Demo: TaskSpec-based test generation and property-checked solver.

This script:
- Defines a simple TaskSpec for sorting a list of integers.
- Generates random tests from the task's input_shape.
- Runs a candidate solver implementation in the pythonic sandbox.
- Checks each result against the task's python_lambda oracle.
"""

from __future__ import annotations

from biomimicry.pythonic.tasks import (
    TaskSpec,
    TestCase,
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
        task_id="demo_sort",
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


def build_candidate_sort_solver() -> str:
    """Return candidate Python code implementing solve(input_data)."""

    return """
def solve(xs):
    # Use Python's built-in sorted for simplicity.
    return sorted(xs)
"""


def main() -> None:
    task = build_sort_task()
    tests = generate_tests_from_task(task, num_tests=20)
    candidate_code = build_candidate_sort_solver()

    passed = 0
    for idx, test in enumerate(tests, start=1):
        ok = check_solution(candidate_code, test, timeout_ms=500)
        if ok:
            passed += 1
        print(f"Test {idx:02d}: input={test.input!r} -> {'PASS' if ok else 'FAIL'}")

    print()
    print(f"Summary: {passed}/{len(tests)} tests passed.")


if __name__ == "__main__":
    main()

