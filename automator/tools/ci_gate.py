#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Tuple, List, Dict, Any

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, 'automator')
BACKLOG_DIR = os.path.join(ROOT, 'backlog')
BACKLOG_ACTIONS = os.path.join(BACKLOG_DIR, 'actions.jsonl')


def _run(cmd: list, timeout: int = 600) -> Tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ''), (p.stderr or '')


def _append_backlog(entry: Dict[str, Any]) -> None:
    Path(BACKLOG_DIR).mkdir(parents=True, exist_ok=True)
    with open(BACKLOG_ACTIONS, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry) + '\n')


def run_ci_gate() -> Dict[str, Any]:
    # 1) Sync registry from actions
    _run([AUTOMATOR, 'sync-registry'])

    # 2) Property tests
    rc, pout, perr = _run([AUTOMATOR, 'property-tests'])
    failures = 0
    try:
        prop = json.loads(pout.strip().splitlines()[-1]) if pout.strip() else {"summary": {"failures": 1}}
    except Exception:
        prop = {"summary": {"failures": 1}}
    failures += int(prop.get('summary', {}).get('failures', 0))
    if prop.get('results'):
        for r in prop['results']:
            if not r.get('ok', True) and 'summary' not in r:
                _append_backlog({
                    'type': 'property-failure',
                    'action': r.get('action'),
                    'version': r.get('version'),
                    'input': r.get('input'),
                    'error': r.get('error'),
                    'details': r.get('details'),
                })

    # 3) Golden tests (parse line JSONs with status)
    rc2, gout, gerr = _run([AUTOMATOR, 'test-golden'])
    golden_failures = 0
    for line in gout.splitlines():
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if 'status' in obj and obj.get('status') == 'FAIL':
            golden_failures += 1
            _append_backlog({
                'type': 'golden-failure',
                'test': obj.get('test'),
            })
    failures += golden_failures

    # 4) JSON reliability tests for planning outputs
    rc3, jout, jerr = _run([AUTOMATOR, 'json-reliability-test', '--runs', '20'])
    try:
        jr = json.loads(jout.strip().splitlines()[-1]) if jout.strip() else {'pass_rate': 0}
    except Exception:
        jr = {'pass_rate': 0}
    pr = float(jr.get('pass_rate', 0))
    if pr < 0.95:
        _append_backlog({'type': 'json-reliability', 'pass_rate': pr, 'runs': jr.get('runs'), 'ok': jr.get('ok')})

    # 5) Schema reliability tests (vet + hydrate + validate)
    rc4, sout, serr = _run([AUTOMATOR, 'schema-reliability-test'])
    try:
        sr = json.loads(sout.strip().splitlines()[-1]) if sout.strip() else {'pass_rate': 1.0}
    except Exception:
        sr = {'pass_rate': 0.0}
    spr = float(sr.get('pass_rate', 0))
    if spr < 0.95:
        _append_backlog({'type': 'schema-reliability', 'pass_rate': spr, 'ok': sr.get('ok')})

    return {'ok': failures == 0, 'failures': failures}


essential_env = ('AUTOMATOR_MODE',)


def main() -> None:
    ap = argparse.ArgumentParser(description='CI gate: sync registry, run property+golden tests, backlog failures')
    ap.add_argument('--warn-only', action='store_true', help='Do not fail the gate; emit backlog warnings only')
    args = ap.parse_args()
    out = run_ci_gate()
    if args.warn_only and not out['ok']:
        print(json.dumps({'ok': True, 'failures': out['failures'], 'mode': 'warn-only'}))
        raise SystemExit(0)
    else:
        print(json.dumps(out))
        if not out['ok']:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
