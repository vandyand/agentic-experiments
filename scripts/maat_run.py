#!/usr/bin/env python3
"""
Run MAAT (multi-agent assessment team) against a MACGT and print a
structured capability report as JSON.

Usage:
    python scripts/maat_run.py

Behavior:
    - If runs/latest_macgt_team_spec.json exists, use it as the team spec.
    - Otherwise, hydrate a default four-stage MACGT team spec from a
      natural-language description, save it there, and use that.
    - Run MAAT over the team and print the MacgtAssessmentReport JSON.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

# Ensure repo root is on sys.path so we can import local modules when
# running this script as `python scripts/maat_run.py`.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from macgt_team_spec import MacgtTeamSpec, hydrate_team_spec, team_spec_to_team_definition
from maat_assessment import run_maat_assessment


def _ensure_team_spec() -> MacgtTeamSpec:
    """Load or hydrate the latest MACGT team spec."""

    spec_path = ROOT / "runs" / "latest_macgt_team_spec.json"
    spec_path.parent.mkdir(parents=True, exist_ok=True)

    if spec_path.is_file():
        print(f"[maat_run] Using existing team spec at {spec_path}")
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        return MacgtTeamSpec.from_dict(data)

    print("[maat_run] No existing team spec found; hydrating a default four-stage team...")
    desc = (
        "A four-stage codegen team:\n"
        "- 'spec' refines the natural-language problem into a precise spec,\n"
        "- 'planner' sketches an implementation plan,\n"
        "- 'coder' writes Python code,\n"
        "- 'reviewer' inspects the code for correctness and complexity.\n"
        "Edges: spec -> planner -> coder -> reviewer (fork: if review is bad, "
        "send back to coder).\n"
    )
    spec = hydrate_team_spec(desc)
    spec_path.write_text(json.dumps(spec.__dict__, indent=2), encoding="utf-8")
    print(f"[maat_run] Wrote hydrated team spec to {spec_path}")
    return spec


def main() -> int:
    print(f"[maat_run] Repo root: {ROOT}")

    spec = _ensure_team_spec()
    team_def = team_spec_to_team_definition(spec)

    print(f"[maat_run] Running MAAT assessment for team_id={team_def.id}...")
    report = run_maat_assessment(team_def)

    print("\n[maat_run] Assessment report:")
    print(json.dumps(report.__dict__, indent=2))

    print("\n[maat_run] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

