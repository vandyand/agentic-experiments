"""Solver generation and validation helpers for the pythonic layer.

This module will host:

- JSON Schema definitions for solver outputs (function name/code/etc.).
- AST-based syntax validation helpers.
- Thin wrappers around the LLM backend for structured solver generation.

Phase 3 of `pythonic/ROADMAP.md` will flesh out these utilities.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Tuple

from .. import ROOT
from ..llm_backend import LLMBackendError, OpenAIJSONClient
from .tasks import TaskSpec, check_solution, generate_tests_from_task


SOLVER_OUTPUT_SCHEMA_PATH = ROOT / "schemas" / "biomimicry" / "pythonic_solver_output.vetted.json"


def load_solver_output_schema() -> Dict[str, Any]:
    """Load the vetted JSON Schema describing solver outputs."""

    with SOLVER_OUTPUT_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def validate_python_syntax(code: str) -> Tuple[bool, str]:
    """Validate that the given code is syntactically-correct Python.

    Returns a tuple of `(is_valid, error_message)`, where `error_message`
    is an empty string on success.
    """

    try:
        ast.parse(code)
        return True, ""
    except SyntaxError as exc:
        return False, str(exc)


@dataclass
class SolverGenerationResult:
    """Structured result from an LLM-based solver generation call.

    Attributes
    ----------
    raw:
        Raw JSON object returned by the LLM.
    valid_syntax:
        True if `function_code` parsed cleanly via `ast.parse`.
    syntax_error:
        Human-readable syntax error message when `valid_syntax` is False.
    sanity_tests_run:
        Number of quick sanity tests executed against the generated solver.
    sanity_tests_passed:
        Number of sanity tests that passed.
    """

    raw: Dict[str, Any]
    valid_syntax: bool
    syntax_error: str = ""
    sanity_tests_run: int = 0
    sanity_tests_passed: int = 0

    @property
    def function_name(self) -> str:
        return str(self.raw.get("function_name", ""))

    @property
    def function_code(self) -> str:
        return str(self.raw.get("function_code", ""))


def generate_solver_code(
    task: TaskSpec,
    solver_prompt: str,
    *,
    sanity_tests: int = 0,
    timeout_ms: int = 1000,
) -> SolverGenerationResult:
    """Call the LLM to generate a candidate Python solver function.

    This helper:
    - Loads the vetted `PythonicSolverOutput` schema.
    - Calls `OpenAIJSONClient.complete_json` in strict schema mode.
    - Validates that `function_code` parses as Python.
    - Returns a `SolverGenerationResult` with syntax metadata attached.
    """

    schema = load_solver_output_schema()
    client = OpenAIJSONClient()

    user_prompt = (
        "You are an expert Python programmer solving a constraint-specified problem.\n\n"
        "TASK DESCRIPTION:\n"
        f"{task.description}\n\n"
        "INPUT SHAPE:\n"
        f"{json.dumps(task.input_shape, indent=2, ensure_ascii=False)}\n\n"
        "OUTPUT SHAPE:\n"
        f"{json.dumps(task.output_shape, indent=2, ensure_ascii=False)}\n\n"
        "VERIFICATION ORACLE (python_lambda):\n"
        f"{task.verification_oracle.python_lambda!r}\n\n"
        "Write a Python function that satisfies the oracle and respects the input/output shapes."
    )

    try:
        raw_output = client.complete_json(
            schema=schema,
            prompt=user_prompt,
            system_prompt=solver_prompt,
        )
    except LLMBackendError as exc:
        raise LLMBackendError(f"generate_solver_code failed: {exc}") from exc

    code = str(raw_output.get("function_code", ""))
    is_valid, err = validate_python_syntax(code)

    result = SolverGenerationResult(
        raw=raw_output,
        valid_syntax=is_valid,
        syntax_error=err,
        sanity_tests_run=0,
        sanity_tests_passed=0,
    )

    # Optional: run quick sanity tests through the existing sandbox + oracle
    # harness when the syntax is valid. This reuses the same property-based
    # testing machinery we use elsewhere, but on a much smaller sample.
    if is_valid and sanity_tests > 0:
        tests = generate_tests_from_task(task, num_tests=sanity_tests)
        passed = 0
        for t in tests:
            if check_solution(code, t, timeout_ms=timeout_ms):
                passed += 1
        result.sanity_tests_run = len(tests)
        result.sanity_tests_passed = passed

    return result


__all__ = [
    "SOLVER_OUTPUT_SCHEMA_PATH",
    "load_solver_output_schema",
    "validate_python_syntax",
    "SolverGenerationResult",
    "generate_solver_code",
]

