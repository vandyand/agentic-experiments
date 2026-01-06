"""End-to-end demo: LLM-generated Python solver with property checks.

Flow:
- Define a TaskSpec (sorting a list of integers).
- Ask the LLM (via OpenAIJSONClient) to generate a solver function.
- Validate the generated code's syntax.
- Execute the solver in the pythonic sandbox and check it against
  property-based tests derived from the TaskSpec.
"""

from __future__ import annotations

from biomimicry.llm_backend import LLMBackendError
from biomimicry.pythonic.tasks import (
    TaskSpec,
    VerificationOracle,
    check_solution,
    generate_tests_from_task,
)
from biomimicry.pythonic.solvers import SolverGenerationResult, generate_solver_code


def build_sort_task() -> TaskSpec:
    """Re-use the simple integer-sorting TaskSpec from the earlier demo."""

    oracle = VerificationOracle(
        type="python_lambda",
        python_lambda="lambda result, inp: isinstance(result, list) and sorted(inp) == result",
    )
    return TaskSpec(
        task_id="demo_sort_llm",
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
    task = build_sort_task()

    # System prompt steering the solver generation.
    solver_prompt = (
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
        "standard library.\n"
    )

    print("== Pythonic solver demo (LLM-generated) ==")
    print("Task description:", task.description)
    print()

    try:
        gen_result: SolverGenerationResult = generate_solver_code(
            task,
            solver_prompt,
            sanity_tests=5,
            timeout_ms=1000,
        )
    except LLMBackendError as exc:
        print("LLM backend error while generating solver code:")
        print(exc)
        return

    print("Generated function_name:", gen_result.function_name)
    print(
        f"Sanity tests: {gen_result.sanity_tests_passed}/"
        f"{gen_result.sanity_tests_run} passed on quick check."
    )
    if not gen_result.valid_syntax:
        print("Generated code has syntax errors:")
        print(gen_result.syntax_error)
        print("Raw function_code:\n", gen_result.function_code)
        return

    candidate_code = gen_result.function_code
    print("Generated function_code:\n")
    print(candidate_code)
    print("\nRunning property-based tests...\n")

    tests = generate_tests_from_task(task, num_tests=10)
    passed = 0
    for idx, test in enumerate(tests, start=1):
        ok = check_solution(candidate_code, test, timeout_ms=1000)
        if ok:
            passed += 1
        print(f"Test {idx:02d}: input={test.input!r} -> {'PASS' if ok else 'FAIL'}")

    print()
    print(f"Summary: {passed}/{len(tests)} tests passed.")


if __name__ == "__main__":
    main()

