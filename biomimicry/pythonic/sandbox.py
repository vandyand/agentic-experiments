"""Restricted execution sandbox for candidate Python solver code.

This module will implement:

- AST-based import scanning to enforce an allowlist of stdlib modules.
- A narrowed `__builtins__` environment with only safe primitives.
- `run_solver_with_timeout` for executing a `solve(input_data)` function
  under strict time and resource limits.

Initial implementation focuses on the simplest pragmatic option:
`exec` with restricted globals plus a timeout helper.
"""

from __future__ import annotations

import ast
import math
import signal
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from io import StringIO
from typing import Any, Callable, Dict, Mapping


class SandboxError(RuntimeError):
    """Raised when sandboxed code violates safety constraints."""


@dataclass
class SandboxConfig:
    """Configuration for the Python execution sandbox."""

    timeout_ms: int = 1000


# Whitelisted standard-library modules that candidate code may import.
ALLOWED_MODULES: Mapping[str, bool] = {
    "math": True,
    "collections": True,
    "itertools": True,
    "functools": True,
    "bisect": True,
    "heapq": True,
    # Regex is often used in feature engineering and is safe here.
    "re": True,
}

# Whitelisted builtins exposed to candidate code.
ALLOWED_BUILTINS: Dict[str, object] = {
    "abs": abs,
    "len": len,
    "range": range,
    "int": int,
    "float": float,
    "str": str,
    "list": list,
    "dict": dict,
    "set": set,
    "tuple": tuple,
    "zip": zip,
    "enumerate": enumerate,
    "sorted": sorted,
    "reversed": reversed,
    "sum": sum,
    "min": min,
    "max": max,
    "any": any,
    "all": all,
    "bool": bool,
    "isinstance": isinstance,
}


def _scan_imports_for_safety(code: str) -> None:
    """Raise SandboxError if code imports a non-whitelisted module."""

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise SandboxError(f"Code has syntax error before execution: {exc}") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_name = (alias.name or "").split(".")[0]
                if root_name and root_name not in ALLOWED_MODULES:
                    raise SandboxError(f"Import '{alias.name}' is not allowed in sandbox.")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            root_name = module.split(".")[0]
            if root_name and root_name not in ALLOWED_MODULES:
                raise SandboxError(f"Import from '{module}' is not allowed in sandbox.")


def _timeout_call(fn: Callable[[], Any], timeout_ms: int) -> Any:
    """Execute `fn` with a wall-clock timeout using `signal.alarm`.

    On timeout, raises `TimeoutError`.
    """

    if timeout_ms <= 0:
        return fn()

    seconds = max(1, int(math.ceil(timeout_ms / 1000.0)))

    def _handle_timeout(signum: int, frame: Any) -> None:  # pragma: no cover - signal path
        raise TimeoutError(f"Execution exceeded timeout of {timeout_ms} ms")

    previous_handler = signal.getsignal(signal.SIGALRM)
    signal.signal(signal.SIGALRM, _handle_timeout)
    signal.alarm(seconds)
    try:
        return fn()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous_handler)


def run_solver_with_timeout(code: str, input_data: Any, timeout_ms: int | None = None) -> Any:
    """Execute candidate code in a restricted environment.

    The candidate code is expected to define a callable `solve` symbol:

    ```python
    def solve(input_data):
        ...
    ```

    Safety and execution model:
    - AST is scanned to forbid non-whitelisted imports.
    - Globals expose only `ALLOWED_BUILTINS` and pre-imported safe modules.
    - Execution is wrapped in a coarse-grained timeout via `signal.alarm`.
    - On timeout or runtime error, returns `None`.
    """

    effective_timeout = timeout_ms if timeout_ms is not None else SandboxConfig().timeout_ms

    # 1) Pre-parse and validate imports.
    _scan_imports_for_safety(code)

    # 2) Construct restricted globals.
    restricted_globals: Dict[str, Any] = {
        "__builtins__": ALLOWED_BUILTINS,
    }
    for module_name in ALLOWED_MODULES:
        # Import allowed modules explicitly and expose them by name.
        restricted_globals[module_name] = __import__(module_name)

    # 3) Define an execution wrapper that:
    #    - execs the code in the restricted environment,
    #    - retrieves `solve`,
    #    - calls it with `input_data`,
    #    - captures stdout/stderr (discarded for now but could be logged).
    def _execute() -> Any:
        stdout_buffer = StringIO()
        stderr_buffer = StringIO()
        with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
            exec(code, restricted_globals, None)
            fn = restricted_globals.get("solve")
            if not callable(fn):
                raise SandboxError("Sandboxed code did not define a callable `solve` function.")
            return fn(input_data)

    try:
        return _timeout_call(_execute, timeout_ms=effective_timeout)
    except TimeoutError:
        # Treat timeouts as safe failures; caller can interpret `None` as failure.
        return None
    except SandboxError:
        # Surface sandbox configuration / safety violations to the caller.
        raise
    except Exception:
        # Swallow all other runtime errors from candidate code and return None to
        # keep higher-level loops robust. These should be treated as test failures.
        return None


__all__ = [
    "SandboxError",
    "SandboxConfig",
    "ALLOWED_MODULES",
    "ALLOWED_BUILTINS",
    "run_solver_with_timeout",
]


