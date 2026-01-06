"""Demo: PythonicFitnessEvaluator on hand-written and LLM solvers."""

from __future__ import annotations

from biomimicry.pythonic.fitness import PythonicFitnessEvaluator
from biomimicry.pythonic.tasks import TaskSpec, VerificationOracle
from biomimicry.pythonic.solvers import generate_solver_code, SolverGenerationResult
from biomimicry.llm_backend import LLMBackendError


def build_sort_task() -> TaskSpec:
    oracle = VerificationOracle(
        type="python_lambda",
        python_lambda="lambda result, inp: isinstance(result, list) and sorted(inp) == result",
    )
    return TaskSpec(
        task_id="fitness_demo_sort",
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
        examples=[{"input": [3, 1, 2], "output": [1, 2, 3]}],
    )


def main() -> None:
    task = build_sort_task()
    evaluator = PythonicFitnessEvaluator()

    print("== Pythonic fitness demo ==")
    print("Task:", task.description)
    print()

    # 1) Hand-written baseline solver.
    baseline_code = """
def solve(input_data):
    return sorted(input_data)
"""
    baseline_result = evaluator.evaluate_solver(baseline_code, task, num_tests=30)
    print(
        f"Baseline solver fitness: {baseline_result.fitness:.3f} "
        f"({baseline_result.tests_passed}/{baseline_result.tests_run} passed)"
    )
    print()

    # 2) LLM-generated solver via generate_solver_code.
    solver_prompt = (
        "You are an expert Python programmer.\n"
        "Given a task description and a python_lambda oracle, write a correct "
        "and efficient Python solver.\n"
    )

    try:
        gen: SolverGenerationResult = generate_solver_code(task, solver_prompt, sanity_tests=5)
    except LLMBackendError as exc:
        print("LLM backend error while generating solver code:")
        print(exc)
        return

    print("LLM-generated solver syntax valid:", gen.valid_syntax)
    print(
        f"LLM solver sanity: {gen.sanity_tests_passed}/"
        f"{gen.sanity_tests_run} quick tests passed"
    )
    llm_code = gen.function_code

    llm_result = evaluator.evaluate_solver(llm_code, task, num_tests=30)
    print(
        f"LLM solver fitness: {llm_result.fitness:.3f} "
        f"({llm_result.tests_passed}/{llm_result.tests_run} passed)"
    )


if __name__ == "__main__":
    main()

