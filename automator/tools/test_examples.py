#!/usr/bin/env python3
import argparse
import os
import sys
from pathlib import Path
from typing import List, Tuple
import json

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")
EXAMPLES_DIR = os.path.join(ROOT, "examples")


def run_cmd(cmd: List[str]) -> Tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def find_examples() -> List[Path]:
    p = Path(EXAMPLES_DIR)
    if not p.exists():
        return []
    files: List[Path] = []
    for ext in ("*.yaml", "*.yml", "*.json"):
        files.extend(sorted(p.glob(ext)))
    # Keep only workflows: JSON/YAML with kind=process and nodes present
    workflows: List[Path] = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
            if f.suffix in (".yaml", ".yml"):
                try:
                    import yaml  # type: ignore
                except Exception:
                    continue
                data = yaml.safe_load(text)
            else:
                data = json.loads(text)
            if isinstance(data, dict) and data.get("kind") == "process" and isinstance(data.get("nodes"), list):
                workflows.append(f)
        except Exception:
            continue
    return workflows


def main() -> None:
    ap = argparse.ArgumentParser(description="Validate, dry-run, run, and check specs for example workflows")
    ap.add_argument("--pattern", help="Optional glob to filter examples (e.g., *arxiv*.yaml)")
    args = ap.parse_args()

    examples = find_examples()
    if args.pattern:
        examples = [e for e in examples if e.match(args.pattern)]

    if not examples:
        print("No example workflows found.")
        raise SystemExit(2)

    print(f"Found {len(examples)} example(s). Running validate + dry-run + run/check (when spec present)...\n")

    any_fail = False
    results: List[Tuple[str, str, str, str, str]] = []  # (file, validate, dryrun, run, check)

    for wf in examples:
        validate_rc, vout, verr = run_cmd([AUTOMATOR, "validate", str(wf)])
        vstatus = "OK" if validate_rc == 0 else "FAIL"
        if validate_rc != 0:
            any_fail = True
        dry_rc, dout, derr = run_cmd([AUTOMATOR, "dry-run", str(wf)])
        dstatus = "OK" if dry_rc == 0 else "FAIL"
        if dry_rc != 0:
            any_fail = True
        # Attempt real run
        run_rc, rout, rerr = run_cmd([AUTOMATOR, "run", str(wf)])
        rstatus = "OK" if run_rc == 0 else "FAIL"
        if run_rc != 0:
            any_fail = True
        # Check spec if sibling spec exists
        cstatus = "SKIP"
        spec_guess = Path(str(wf)).with_suffix("").as_posix()
        spec_json = Path(str(wf)).with_suffix(".spec.json")
        if spec_json.exists():
            crc, cout, cerr = run_cmd([AUTOMATOR, "check", str(wf), "--spec", str(spec_json)])
            cstatus = "OK" if crc == 0 else "FAIL"
            if crc != 0:
                any_fail = True
        results.append((str(wf), vstatus, dstatus, rstatus, cstatus))
        print(f"- {wf.name}: validate={vstatus}, dry-run={dstatus}, run={rstatus}, check={cstatus}")
        if validate_rc != 0:
            print(vout + verr)
        if dry_rc != 0:
            print(dout + derr)
        if run_rc != 0:
            print(rout + rerr)

    print("\nSummary:")
    ok_count = sum(1 for _, v, d, r, c in results if v == "OK" and d == "OK")
    print(f"- Passed validate+dry-run: {ok_count}/{len(results)}")
    run_ok = sum(1 for _, v, d, r, c in results if r == "OK")
    print(f"- Passed run: {run_ok}/{len(results)}")
    checkables = [1 for _, _, _, _, c in results if c in {"OK", "FAIL"}]
    check_ok = sum(1 for _, v, d, r, c in results if c == "OK")
    if checkables:
        print(f"- Passed check: {check_ok}/{len(checkables)}")

    raise SystemExit(0 if not any_fail else 3)


if __name__ == "__main__":
    main()
