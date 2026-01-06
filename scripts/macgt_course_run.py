#!/usr/bin/env python3
"""
Run a small course of coding challenges across multiple MACGTs and
summarize their performance.

Usage:
    python scripts/macgt_course_run.py
"""

from __future__ import annotations

import json
from pathlib import Path
import os
import sys

# Ensure repo root is on sys.path so we can import local modules when
# running this script as `python scripts/macgt_course_run.py`.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from macgt_course import run_course


def main() -> int:
    print(f"[macgt_course_run] Repo root: {ROOT}")

    parallel_tasks_env = os.getenv("MACGT_PARALLEL_TASKS", "1")
    parallel_tasks = parallel_tasks_env.lower() not in ("0", "false", "no")

    summary = run_course(verbose=True, parallel_tasks=parallel_tasks)

    print("\n[macgt_course_run] Course summary:")
    print(json.dumps(summary, indent=2))

    print("\n[macgt_course_run] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

