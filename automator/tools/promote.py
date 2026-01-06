#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")


def _run(cmd: list, timeout: int = 300) -> Tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def validate(path: str) -> Tuple[bool, str]:
    rc, out, err = _run([AUTOMATOR, "validate", path, "--mode", "verify"])
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def dry_run(path: str) -> Tuple[bool, str]:
    rc, out, err = _run([AUTOMATOR, "dry-run", path, "--mode", "verify"])
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def canary_run(path: str) -> Tuple[bool, str]:
    env = os.environ.copy()
    env["AUTOMATOR_MODE"] = "prod"
    rc, out, err = _run([AUTOMATOR, "run", path, "--mode", "prod"], timeout=600)
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def main() -> None:
    ap = argparse.ArgumentParser(description="Promote workflow to production: validate -> dry-run -> canary -> pin")
    ap.add_argument("workflow", help="Path to workflow YAML/JSON file")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "runs", "promoted"), help="Directory to pin promoted workflows")
    ap.add_argument("--canary", action="store_true", help="Execute a single canary run before pinning")
    ap.add_argument("--shadow", type=int, default=0, help="Run N shadow runs in prod mode and require all to pass")
    ap.add_argument("--skip-tests", action="store_true", help="Skip property/golden tests before promotion")
    args = ap.parse_args()

    wf_path = os.path.abspath(args.workflow)
    # Pre-flight tests
    if not args.skip_tests:
        rc, t_out, t_err = _run([AUTOMATOR, 'ci-gate'])
        if rc != 0:
            print("PROMOTE_FAILED: CI gate failed")
            print(t_out + t_err)
            raise SystemExit(2)

    ok, out = validate(wf_path)
    if not ok:
        print("PROMOTE_FAILED: validation failed")
        print(out)
        raise SystemExit(2)

    ok, out = dry_run(wf_path)
    if not ok:
        print("PROMOTE_FAILED: dry-run failed")
        print(out)
        raise SystemExit(3)

    if args.canary:
        ok, out = canary_run(wf_path)
        if not ok:
            print("PROMOTE_FAILED: canary run failed")
            print(out)
            raise SystemExit(4)

    if args.shadow > 0:
        passes = 0
        for i in range(args.shadow):
            ok, out = canary_run(wf_path)
            if ok:
                passes += 1
            else:
                print(f"PROMOTE_FAILED: shadow run {i+1}/{args.shadow} failed")
                print(out)
                raise SystemExit(5)

    # Pin
    ts = time.strftime('%Y%m%d_%H%M%S', time.gmtime())
    out_dir = os.path.abspath(args.out_dir)
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    ext = ".yaml" if wf_path.endswith((".yaml",".yml")) else ".json"
    pinned = os.path.join(out_dir, f"workflow_{ts}{ext}")
    shutil.copy2(wf_path, pinned)
    meta = {
        "workflow": wf_path,
        "pinned": pinned,
        "timestamp": ts,
        "mode": "prod",
    }
    Path(pinned + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "pinned": pinned}))


if __name__ == "__main__":
    main()
