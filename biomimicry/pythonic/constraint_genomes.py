"""Python-based constraint genomes for graph tasks.

This module introduces a lightweight abstraction for representing graph
constraints as *Python functions* rather than as nodes in a fixed CFG
or AST. A `ConstraintGenome` bundles:

- A human-readable name.
- A callable `evaluator(nodes, node_data, adj) -> float` that returns a
  non-negative loss value (0.0 == perfect satisfaction, larger values
  indicate stronger violations).
- The original source code for the evaluator, so that LLMs and tooling
  can mutate it directly.

These genomes are compiled using a restricted environment that reuses
the pythonic sandbox's import-allowlist, but they are *not* executed
under a timeout—they are expected to be small, fast numerical
functions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Sequence

from .sandbox import (
    SandboxError,
    ALLOWED_MODULES,
    ALLOWED_BUILTINS,
    _scan_imports_for_safety,  # type: ignore[attr-defined]
)


ConstraintFn = Callable[
    [Sequence[int], Sequence[Dict[str, Any]], Sequence[Sequence[int]]],
    float,
]


@dataclass
class ConstraintGenome:
    """Python-based constraint genome for graph tasks.

    Parameters
    ----------
    name:
        Human-friendly identifier for logging / introspection.
    evaluator:
        Callable implementing the loss function
        `loss(nodes, node_data, adj) -> float`.
    serialized_code:
        Source code string from which `evaluator` was compiled. This is
        used for LLM-based mutation and for offline inspection.
    """

    name: str
    evaluator: ConstraintFn
    serialized_code: str

    def loss(
        self,
        nodes: Sequence[int],
        node_data: Sequence[Dict[str, Any]],
        adj: Sequence[Sequence[int]],
    ) -> float:
        """Evaluate this genome on a candidate certificate.

        The convention is:
        - 0.0  => perfect satisfaction of all constraints.
        - >0.0 => increasingly severe violations.
        - Very large values (e.g. 1e6) are reserved for invalid /
          degenerate candidates or evaluator failures.
        """

        try:
            value = self.evaluator(nodes, node_data, adj)
        except Exception:
            return 1e6

        try:
            v = float(value)
        except Exception:
            return 1e6

        if v < 0:
            # Clamp negative values to 0 to keep the interpretation as a
            # non-negative penalty signal.
            return 0.0
        return v


def compile_constraint_genome(name: str, code: str) -> ConstraintGenome:
    """Compile a `ConstraintGenome` from Python source.

    The `code` string is expected to define a top-level function with
    the signature:

    .. code-block:: python

        def evaluate_loss(nodes, node_data, adj):
            ...

    where:
    - `nodes` is a sequence of integer node indices,
    - `node_data[i]` is a dict of attributes for node i,
    - `adj` is an n x n adjacency matrix of 0/1 values.

    Safety model
    ------------
    - Imports are scanned using the same allowlist as the solver sandbox
      (`ALLOWED_MODULES`).
    - Globals expose only `ALLOWED_BUILTINS` plus imports from the
      allowlisted modules.
    - We do *not* install a timeout wrapper here; constraint genomes are
      expected to be small, pure numerical functions. If they misbehave,
      callers should treat large loss values as a signal.
    """

    if not isinstance(code, str):
        raise SandboxError("Constraint genome source must be a string.")

    # Reuse the sandbox's import scanner to enforce the module allowlist.
    _scan_imports_for_safety(code)

    # Construct restricted globals.
    restricted_globals: Dict[str, Any] = {
        "__builtins__": ALLOWED_BUILTINS,
    }
    for module_name in ALLOWED_MODULES:
        restricted_globals[module_name] = __import__(module_name)

    namespace: Dict[str, Any] = {}
    exec(code, restricted_globals, namespace)

    fn = namespace.get("evaluate_loss")
    if not callable(fn):
        raise SandboxError(
            "Constraint genome code must define a callable "
            "`evaluate_loss(nodes, node_data, adj)` function."
        )

    # Wrap the raw function in a ConstraintGenome for structured use.
    return ConstraintGenome(name=name, evaluator=fn, serialized_code=code)


__all__ = [
    "ConstraintGenome",
    "ConstraintFn",
    "compile_constraint_genome",
]

