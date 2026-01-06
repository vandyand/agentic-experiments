#!/usr/bin/env python3
"""
Run MATT (multi-agent trajectory team) for a high-level goal and print the
resulting trajectory JSON. Optionally, also run MAPTST using that trajectory.

Usage:
    python scripts/matt_run.py "High-level goal description"
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure repo root is on sys.path so we can import local modules when
# running this script as `python scripts/matt_run.py`.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from matt_trajectory import run_matt_plus_maptst


def main() -> int:
    if len(sys.argv) < 2:
        print(
            "Usage: python scripts/matt_run.py \"High-level goal description\"",
            file=sys.stderr,
        )
        return 1

    goal = sys.argv[1]
    print(f"[matt_run] Repo root: {ROOT}")
    print(f"[matt_run] Goal: {goal}")

    trajectory, plan = run_matt_plus_maptst(goal)

    print("\n[matt_run] Trajectory (MattTrajectory):")
    print(json.dumps(trajectory.to_dict(), indent=2))

    print("\n[matt_run] Plan schedule from MAPTST (MaptstPlanSchedule):")
    print(json.dumps(plan.to_dict(), indent=2))

    print("\n[matt_run] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

