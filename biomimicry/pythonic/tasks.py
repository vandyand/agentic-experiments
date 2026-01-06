"""Task and oracle specifications for the pythonic layer.

This module encodes the "structured openness" design described in
`pythonic/docs/setup.info` and `biomimicry/docs/other-stuff.info`:

- Tasks are open-ended in their natural-language `description`.
- Input/output have lightweight `*_shape` descriptors rather than
  rigid, heavily-enumerated types.
- Verification is centered on explicit oracles, starting with
  `python_lambda` but extensible to executable specs, equivalence
  classes, and statistical tests.

The models here are intentionally small and JSON-friendly so they can
be used both directly in Python and as Schemaon input/output payloads.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field, asdict
import json
import random
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional

from .. import ROOT
from .sandbox import ALLOWED_BUILTINS, ALLOWED_MODULES, run_solver_with_timeout


OracleType = Literal["python_lambda", "executable_spec", "equivalence_class", "statistical_test"]


# Canonical JSON Schema locations for TaskSpec and VerificationOracle. These
# schemas are intended to be (re)generated and vetted via:
#   openai_json_schemas/openai_gen_vetted_schema.sh
TASK_SPEC_SCHEMA_PATH = ROOT / "schemas" / "biomimicry" / "pythonic_task_spec.vetted.json"
VERIFICATION_ORACLE_SCHEMA_PATH = ROOT / "schemas" / "biomimicry" / "pythonic_verification_oracle.vetted.json"


# Names that are always allowed in oracle lambdas, in addition to the
# argument names of the lambda itself and the whitelisted builtins.
ORACLE_SAFE_GLOBALS: set[str] = set(ALLOWED_BUILTINS.keys()) | set(ALLOWED_MODULES.keys())


@dataclass
class VerificationOracle:
    """Verification oracle describing how to check candidate solutions.

    The `type` field determines which of the optional fields is active.
    We start with `python_lambda` and can gradually extend to others.
    """

    type: OracleType
    python_lambda: Optional[str] = None
    executable_spec: Optional[str] = None
    equivalence_class: Optional[str] = None
    statistical_test: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-compatible dict."""

        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VerificationOracle":
        """Hydrate from a JSON-like dict (best-effort, tolerant of extras)."""

        return cls(
            type=data.get("type", "python_lambda"),
            python_lambda=data.get("python_lambda"),
            executable_spec=data.get("executable_spec"),
            equivalence_class=data.get("equivalence_class"),
            statistical_test=data.get("statistical_test"),
        )


@dataclass
class TaskSpec:
    """Open-ended computational task with a structured verification oracle.

    - `description` is intentionally free-form and can describe anything
      from sorting to combinatorial puzzles.
    - `input_shape` / `output_shape` provide minimal type/size hints to
      guide generators and solvers.
    - `verification_oracle` encodes HOW we decide if a candidate solution
      is correct (initially via `python_lambda`).
    - `examples` optionally bootstrap LLM understanding without fully
      specifying the solution space.
    """

    task_id: str
    description: str
    input_shape: Dict[str, Any]
    output_shape: Dict[str, Any]
    verification_oracle: VerificationOracle
    examples: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-compatible dict."""

        data = asdict(self)
        # Ensure nested oracle is also a plain dict (asdict already handles this,
        # but we keep this explicit for clarity and future extensions).
        data["verification_oracle"] = self.verification_oracle.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TaskSpec":
        """Hydrate from a JSON-like dict (best-effort, tolerant of extras)."""

        oracle_data = data.get("verification_oracle") or {}
        oracle = VerificationOracle.from_dict(oracle_data)
        return cls(
            task_id=data.get("task_id", ""),
            description=data.get("description", ""),
            input_shape=data.get("input_shape", {}) or {},
            output_shape=data.get("output_shape", {}) or {},
            verification_oracle=oracle,
            examples=list(data.get("examples") or []),
        )


def load_task_spec_schema() -> Dict[str, Any]:
    """Load the canonical TaskSpec JSON Schema from disk.

    This helper makes it easy for Schemaons or other components to
    request strict JSON-mode hydration for TaskSpec objects.
    """

    with TASK_SPEC_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


@dataclass
class TestCase:
    """Single test case derived from a TaskSpec."""

    input: Any
    oracle: VerificationOracle


def _gen_list_int(shape: Dict[str, Any]) -> Any:
    max_size = int(shape.get("max_size", 10))
    max_size = max(1, min(max_size, 100))
    size_min = int(shape.get("min_size", 0))
    size_min = max(0, min(size_min, max_size))
    n = random.randint(size_min, max_size)
    lo = int(shape.get("min_value", -10))
    hi = int(shape.get("max_value", 10))
    return [random.randint(lo, hi) for _ in range(n)]


def _gen_list_str(shape: Dict[str, Any]) -> Any:
    max_size = int(shape.get("max_size", 10))
    max_size = max(1, min(max_size, 100))
    size_min = int(shape.get("min_size", 0))
    size_min = max(0, min(size_min, max_size))
    n = random.randint(size_min, max_size)
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    max_len = int(shape.get("max_str_len", 8))
    max_len = max(1, min(max_len, 32))

    def rand_str() -> str:
        k = random.randint(1, max_len)
        return "".join(random.choice(alphabet) for _ in range(k))

    return [rand_str() for _ in range(n)]


def _gen_int(shape: Dict[str, Any]) -> Any:
    lo = int(shape.get("min_value", 0))
    hi = int(shape.get("max_value", 100))
    return random.randint(lo, hi)


def _gen_str(shape: Dict[str, Any]) -> Any:
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    max_len = int(shape.get("max_str_len", 16))
    max_len = max(1, min(max_len, 64))
    k = random.randint(1, max_len)
    return "".join(random.choice(alphabet) for _ in range(k))


def _gen_matrix_int(shape: Dict[str, Any]) -> Any:
    """Generate a 2D matrix of ints: List[List[int]]."""

    rows_min = int(shape.get("min_rows", 1))
    rows_max = int(shape.get("max_rows", 5))
    cols_min = int(shape.get("min_cols", 1))
    cols_max = int(shape.get("max_cols", 5))
    rows_min = max(1, min(rows_min, rows_max))
    cols_min = max(1, min(cols_min, cols_max))
    rows = random.randint(rows_min, rows_max)
    cols = random.randint(cols_min, cols_max)
    lo = int(shape.get("min_value", -10))
    hi = int(shape.get("max_value", 10))
    return [[random.randint(lo, hi) for _ in range(cols)] for _ in range(rows)]


INPUT_GENERATORS: Dict[str, Callable[[Dict[str, Any]], Any]] = {
    "List[int]": _gen_list_int,
    "List[str]": _gen_list_str,
    "int": _gen_int,
    "str": _gen_str,
    "matrix[int]": _gen_matrix_int,
}


def _generate_random_input_from_shape(shape: Dict[str, Any]) -> Any:
    """Heuristically sample a random input consistent with `shape`.

    This helper supports a small but extensible subset of shapes:
    - type: List[int], List[str], int, str
    - type: matrix[int] (2D list of ints) via a dedicated generator
    Additional generators can be registered in INPUT_GENERATORS.
    """

    if not isinstance(shape, dict):
        # Fallback: simple list of small ints.
        return [0, 1, 2]

    type_name = str(shape.get("type", "List[int]"))
    generator = INPUT_GENERATORS.get(type_name)
    if generator is not None:
        return generator(shape)

    # Fallback for unknown shapes.
    return [0, 1, 2]


def generate_tests_from_task(task: TaskSpec, num_tests: int = 50) -> List[TestCase]:
    """Auto-generate test cases from a TaskSpec.

    For now, this focuses on the `python_lambda` oracle type. Other
    oracle types (executable specs, statistical tests, etc.) can be
    layered in later without changing the basic TestCase shape.
    """

    tests: List[TestCase] = []
    for _ in range(max(1, num_tests)):
        input_data = _generate_random_input_from_shape(task.input_shape)
        tests.append(TestCase(input=input_data, oracle=task.verification_oracle))
    return tests


def _validate_oracle_lambda(source: str) -> None:
    """AST-validate an oracle lambda to reject unsafe names.

    We allow:
    - The lambda's own argument names (result, input, inp, etc.).
    - Names present in ORACLE_SAFE_GLOBALS (whitelisted builtins/modules).
    Any other Name nodes in the expression are rejected.
    """

    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid oracle lambda syntax: {exc}") from exc

    # Collect argument names from the first lambda expression, if present,
    # and also names that are *bound* as local variables inside the lambda
    # (e.g. comprehension targets like `for x in ...`).
    arg_names: set[str] = set()
    bound_locals: set[str] = set()

    def _collect_binding_names(target: ast.AST) -> None:
        if isinstance(target, ast.Name):
            bound_locals.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                _collect_binding_names(elt)

    for node in ast.walk(tree):
        if isinstance(node, ast.Lambda):
            for arg in node.args.args:
                arg_names.add(arg.arg)
        elif isinstance(node, ast.comprehension):
            _collect_binding_names(node.target)
        elif isinstance(node, ast.For):
            _collect_binding_names(node.target)

    allowed_names = ORACLE_SAFE_GLOBALS | arg_names | bound_locals

    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            # Ignore store contexts (argument definitions, assignments).
            if isinstance(node.ctx, ast.Store):
                continue
            if node.id not in allowed_names:
                raise ValueError(f"Unsafe name in oracle lambda: {node.id!r}")


def _looks_like_reference_solution(tree: ast.AST) -> bool:
    """Heuristically detect \"reference-solution\" style oracles.

    This is intentionally conservative: it flags obviously bad patterns
    such as:
    - `lambda result, inp: result == sorted(inp)`
    - `lambda result, inp: result == some_reference(inp)`
    - `lambda result, inp: result == [1, 2, 3]`

    but should *not* flag typical property checks like:
    - `sum(result) == inp['target']`
    - `all(...) and sorted(result) == sorted(inp)`
    """

    suspicious_name_fragments = ("reference", "solution", "answer", "expected", "ground_truth")

    def _is_suspicious_other_side(expr: ast.AST) -> bool:
        # Literal or container constant: e.g. [1, 2, 3], ("a", "b"), {"x": 1}.
        if isinstance(expr, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
            return True
        if isinstance(expr, ast.Constant) and not isinstance(expr.value, (bool, type(None))):
            return True

        # Calls to common \"teacher\" helpers like sorted/reversed/set.
        if isinstance(expr, ast.Call):
            func = expr.func
            if isinstance(func, ast.Name) and func.id in {"sorted", "reversed", "set"}:
                return True

        # Names that look like \"reference solution\" variables.
        if isinstance(expr, ast.Name):
            lowered = expr.id.lower()
            if any(fragment in lowered for fragment in suspicious_name_fragments):
                return True

        # Attributes like module.reference_solution.
        if isinstance(expr, ast.Attribute):
            attr = expr.attr.lower()
            if any(fragment in attr for fragment in suspicious_name_fragments):
                return True

        return False

    def _expr_mentions_result(expr: ast.AST) -> bool:
        return any(isinstance(n, ast.Name) and n.id in {"result", "candidate"} for n in ast.walk(expr))

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq):
            left = node.left
            right = node.comparators[0]

            # Only flag when one side is (or mentions) result/candidate directly,
            # and the other side looks like a teacher / literal reference.
            if isinstance(left, ast.Name) and left.id in {"result", "candidate"}:
                if _is_suspicious_other_side(right):
                    return True
            if isinstance(right, ast.Name) and right.id in {"result", "candidate"}:
                if _is_suspicious_other_side(left):
                    return True

            # Slightly more general: any comparison where one side *mentions*
            # result/candidate and the other is suspicious.
            if _expr_mentions_result(left) and _is_suspicious_other_side(right):
                return True
            if _expr_mentions_result(right) and _is_suspicious_other_side(left):
                return True

    return False


def is_constraint_only_oracle(source: str) -> bool:
    """Return True if the oracle *appears* constraint-only (not a reference solution).

    This uses a best-effort AST heuristic and is not a formal guarantee.
    """

    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        # Syntactically invalid oracles are handled elsewhere.
        return False

    return not _looks_like_reference_solution(tree)


def _eval_python_lambda(source: str):
    """Evaluate a python_lambda string in a restricted environment."""

    _validate_oracle_lambda(source)

    # Enforce (heuristically) that the oracle is constraint-only rather
    # than a hard-coded reference solution.
    if not is_constraint_only_oracle(source):
        raise ValueError(
            "Oracle lambda appears to encode a reference solution instead of a "
            "constraint-only property. Please reformulate it as a property "
            "check that can be satisfied by multiple implementations."
        )

    # Build a restricted global environment similar to the sandbox.
    env: Dict[str, Any] = {"__builtins__": ALLOWED_BUILTINS}
    for module_name in ALLOWED_MODULES:
        env[module_name] = __import__(module_name)

    return eval(source, env, {})


def check_solution(candidate_code: str, test: TestCase, timeout_ms: int) -> bool:
    """Run candidate code on a test case and evaluate the oracle.

    - Executes the candidate in the pythonic sandbox via
      `run_solver_with_timeout`, expecting a `solve(input)` function.
    - For `python_lambda` oracles:
      - Evaluates the lambda string in a restricted environment.
      - Supports both 1-arg (`lambda result: ...`) and 2-arg
        (`lambda result, input_data: ...`) signatures.
    - Returns True on success, False on any failure.
    """

    oracle = test.oracle
    if oracle.type != "python_lambda":
        # For now we only support python_lambda in the harness.
        return False

    if not isinstance(oracle.python_lambda, str) or not oracle.python_lambda.strip():
        return False

    result = run_solver_with_timeout(candidate_code, test.input, timeout_ms=timeout_ms)
    if result is None:
        return False

    try:
        fn = _eval_python_lambda(oracle.python_lambda)
    except Exception:
        return False

    # Try to accommodate both 1- and 2-argument lambdas.
    try:
        argcount = getattr(fn, "__code__", None).co_argcount  # type: ignore[assignment]
    except Exception:  # pragma: no cover - highly unlikely path
        argcount = 2

    try:
        if argcount == 1:
            ok = fn(result)
        else:
            ok = fn(result, test.input)
    except Exception:
        return False

    return bool(ok)


__all__ = [
    "OracleType",
    "VerificationOracle",
    "TaskSpec",
    "TestCase",
    "generate_tests_from_task",
    "check_solution",
    "is_constraint_only_oracle",
]


