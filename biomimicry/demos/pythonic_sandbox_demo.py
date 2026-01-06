"""Quick sanity checks for the pythonic sandbox.

This demo exercises:

- A simple allowed solver (no imports, trivial computation).
- A solver that tries to import a forbidden module (`os`) and fails.
- A solver that loops forever and is terminated by the timeout.
"""

from __future__ import annotations

from biomimicry.pythonic.sandbox import SandboxError, run_solver_with_timeout


def demo_allowed() -> None:
    code = """
def solve(xs):
    # Return the sum of a list of numbers.
    total = 0
    for x in xs:
        total += x
    return total
"""
    result = run_solver_with_timeout(code, [1, 2, 3, 4], timeout_ms=500)
    print("ALLOWED solver result (expected 10):", result)


def demo_disallowed_import() -> None:
    code = """
import os

def solve(x):
    return os.listdir(".")
"""
    try:
        result = run_solver_with_timeout(code, None, timeout_ms=500)
    except SandboxError as exc:
        print("DISALLOWED import raised SandboxError as expected:", exc)
    else:
        print("DISALLOWED import unexpectedly returned:", result)


def demo_timeout() -> None:
    code = """
def solve(x):
    while True:
        x = x
"""
    result = run_solver_with_timeout(code, 0, timeout_ms=200)
    print("TIMEOUT solver result (expected None due to timeout):", result)


def main() -> None:
    print("== Pythonic sandbox demo ==")
    demo_allowed()
    print()
    demo_disallowed_import()
    print()
    demo_timeout()


if __name__ == "__main__":
    main()

