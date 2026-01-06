#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, 'automator')
BACKLOG_DIR = os.path.join(ROOT, 'backlog')
BACKLOG_WORKFLOWS = os.path.join(BACKLOG_DIR, 'workflows.jsonl')


def run_cmd(cmd: list, timeout: int = 1800) -> Tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ''), (p.stderr or '')


def load_workflow_backlog() -> List[Dict[str, Any]]:
    p = Path(BACKLOG_WORKFLOWS)
    if not p.exists():
        return []
    items: List[Dict[str, Any]] = []
    for ln in p.read_text(encoding='utf-8').splitlines():
        try:
            items.append(json.loads(ln))
        except Exception:
            continue
    return [i for i in items if i.get('status') == 'queued']


def main() -> None:
    ap = argparse.ArgumentParser(description='Autonomous expand: recommend -> synthesize actions -> synthesize workflows')
    ap.add_argument('--actions-engine', choices=['aider','cursor'], default='aider')
    ap.add_argument('--max-iters', type=int, default=5)
    ap.add_argument('--recommender-actions', type=int, default=3)
    ap.add_argument('--recommender-workflows', type=int, default=2)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    # 1) Recommend next items
    rec_cmd = [AUTOMATOR, 'recommender', '--max-actions', str(args.recommender_actions), '--max-workflows', str(args.recommender_workflows)]
    theme = os.environ.get('AUTOMATOR_THEME')
    if theme:
        rec_cmd += ['--theme', theme]
    if args.dry_run:
        rec_cmd.append('--dry-run')
    rc, out, err = run_cmd(rec_cmd)
    print((out + err).strip())
    if rc != 0 and not args.dry_run:
        # Stop pipeline if recommender produced no valid plan
        raise SystemExit(rc)

    if not args.dry_run:
        # 2) Implement actions from backlog
        rc, out, err = run_cmd([AUTOMATOR, 'auto-synth-action', '--from-backlog', '--engine', args.actions_engine, '--max-iters', str(args.max_iters)])
        print((out + err).strip())

    # 3) Synthesize and refine workflows from backlog/workflows entries with goals
    queued = load_workflow_backlog()
    for it in queued:
        goal = it.get('goal') or it.get('name')
        if args.dry_run:
            print(json.dumps({'dry_run': True, 'synth_goal': goal}))
            continue
        # Synthesize IR
        rc, out, err = run_cmd([AUTOMATOR, 'workflow-synthesizer', '--goal', goal])
        print((out + err).strip())
        # Extract path from output json
        try:
            data = json.loads(out.strip().splitlines()[-1])
            wf_path = data.get('ir_path')
        except Exception:
            wf_path = None
        # First refine pass to discover/resolve unknown actions and improve
        if wf_path:
            rc, rout, rerr = run_cmd([AUTOMATOR, 'refine', wf_path, '--max-iters', '3'])
            print((rout + rerr).strip())
        # Implement any queued actions discovered during refine
        rc, aout, aerr = run_cmd([AUTOMATOR, 'auto-synth-action', '--from-backlog', '--engine', args.actions_engine, '--max-iters', str(args.max_iters)])
        print((aout + aerr).strip())
        # Second refine pass to converge
        if wf_path:
            rc, rout2, rerr2 = run_cmd([AUTOMATOR, 'refine', wf_path, '--max-iters', '2'])
            print((rout2 + rerr2).strip())

    print('AUTO_EXPAND_DONE')


if __name__ == '__main__':
    main()
