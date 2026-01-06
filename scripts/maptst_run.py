#!/usr/bin/env python3
"""
Run MAPTST (multi-agent plan task schedule team) for a high-level goal
and print the resulting plan-and-schedule JSON.

Usage:
    python scripts/maptst_run.py "Ship a MAPTST+MACGT demo in 4 weeks"
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure repo root is on sys.path so we can import local modules when
# running this script as `python scripts/maptst_run.py`.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maptst_schedule import run_maptst


def main() -> int:
    if len(sys.argv) < 2:
        print(
            "Usage: python scripts/maptst_run.py \"High-level goal description\"",
            file=sys.stderr,
        )
        return 1

    goal = sys.argv[1]
    print(f"[maptst_run] Repo root: {ROOT}")
    print(f"[maptst_run] Goal: {goal}")

    plan = run_maptst(goal)

    print("\n[maptst_run] Plan schedule:")
    print(json.dumps(plan.to_dict(), indent=2))

    print("\n[maptst_run] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

