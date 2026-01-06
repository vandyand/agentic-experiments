#!/usr/bin/env python3
import argparse
import glob
import json
import os
import subprocess
from typing import Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, 'automator')


def _run(cmd: list, timeout: int = 300) -> Tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ''), (p.stderr or '')


def validate(path: str) -> bool:
    rc, out, err = _run([AUTOMATOR, 'validate', path])
    return rc == 0 and (out.strip().endswith('OK') or out.strip() == 'OK')


def dry_run(path: str) -> bool:
    rc, out, err = _run([AUTOMATOR, 'dry-run', path])
    return rc == 0 and (out.strip().endswith('OK') or out.strip() == 'OK')


def run_flow(path: str) -> bool:
    rc, out, err = _run([AUTOMATOR, 'run', path], timeout=600)
    return rc == 0 and (out.strip().endswith('OK') or out.strip() == 'OK')


def main() -> None:
    ap = argparse.ArgumentParser(description='Run golden tests found under automator/runs/test_*.yaml')
    ap.add_argument('--pattern', default=os.path.join(ROOT, 'runs', 'test_*.yaml'))
    args = ap.parse_args()

    tests = sorted(glob.glob(args.pattern))
    results = []
    for t in tests:
        ok_v = validate(t)
        ok_d = dry_run(t) if ok_v else False
        ok_r = run_flow(t) if ok_d else False
        results.append({'test': t, 'validate': ok_v, 'dry_run': ok_d, 'run': ok_r})
        status = 'PASS' if (ok_v and ok_d and ok_r) else 'FAIL'
        print(json.dumps({'test': t, 'status': status}))
    summary = {'total': len(results), 'passed': sum(1 for r in results if r['validate'] and r['dry_run'] and r['run'])}
    print(json.dumps({'summary': summary}))


if __name__ == '__main__':
    main()
