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
AUTOMATOR = os.path.join(ROOT, 'automator')
SANDBOX_ROOT = os.path.join(ROOT, 'runs', 'sandboxes')


def _run(cmd: list, env: dict | None = None, timeout: int = 600) -> Tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    return p.returncode, (p.stdout or ''), (p.stderr or '')


def ensure_dir(path: str) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)


def sandbox_dir(name: str, fresh: bool) -> str:
    base = os.path.join(SANDBOX_ROOT, name)
    if fresh and os.path.isdir(base):
        shutil.rmtree(base, ignore_errors=True)
    ensure_dir(base)
    return base


def run_pipeline(sb_dir: str, goal_file: str | None, refine: bool, verify_mock: bool) -> dict:
    env = os.environ.copy()
    env['AUTOMATOR_RUNS_DIR'] = sb_dir
    summary: dict = { 'steps': [] }

    # 1) DSL compile
    out_wf = os.path.join(sb_dir, 'workflow.yaml')
    cmd = [AUTOMATOR, 'dsl-compile', '--out', out_wf, '--format', 'yaml', '--allow-unknown']
    if goal_file:
        cmd += ['--dsl-file', os.path.abspath(goal_file)]
    rc, out, err = _run(cmd, env=env, timeout=600)
    summary['steps'].append({'step': 'dsl-compile', 'rc': rc, 'out': out[-500:], 'err': err[-500:], 'workflow': out_wf})
    if rc != 0:
        return summary

    # 1.5) Normalize IR ($ref conversion)
    rcn, outn, errn = _run([AUTOMATOR, 'normalize-ir', out_wf], env=env, timeout=120)
    summary['steps'].append({'step': 'normalize-ir', 'rc': rcn, 'out': outn[-300:], 'err': errn[-300:]})

    # 2) Auto-synth actions
    rc, out, err = _run([AUTOMATOR, 'auto-synth-action', '--from-backlog', '--engine', 'aider', '--max-iters', '3', '--model', 'openrouter/openai/gpt-4o-mini'], env=env, timeout=900)
    summary['steps'].append({'step': 'auto-synth-action', 'rc': rc, 'out': out[-500:], 'err': err[-500:]})
    if rc != 0:
        return summary

    # 3) Optional refine (patch-only)
    if refine:
        rc, out, err = _run([AUTOMATOR, 'refine', out_wf], env=env, timeout=600)
        summary['steps'].append({'step': 'refine', 'rc': rc, 'out': out[-500:], 'err': err[-500:]})
        # continue even if refine fails

    # 4) Verify run
    run_cmd = [AUTOMATOR, 'run', out_wf, '--mode', 'verify']
    if verify_mock:
        run_cmd.append('--mock-io')
    rc, out, err = _run(run_cmd, env=env, timeout=600)
    summary['steps'].append({'step': 'run-verify', 'rc': rc, 'out': out[-500:], 'err': err[-500:]})

    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description='Workflow sandbox runner')
    sub = ap.add_subparsers(dest='cmd', required=True)

    ap_run = sub.add_parser('run', help='Run pipeline in isolated sandbox directory')
    ap_run.add_argument('--name', required=True, help='Sandbox name')
    ap_run.add_argument('--goal-file', help='Path to DSL goal text file')
    ap_run.add_argument('--fresh', action='store_true', help='Delete existing sandbox before run')
    ap_run.add_argument('--no-refine', action='store_true', help='Skip patch refine step')
    ap_run.add_argument('--no-mock', action='store_true', help='Do not mock I/O during verify')

    ap_clean = sub.add_parser('clean', help='Delete sandbox directory')
    ap_clean.add_argument('--name', required=True)

    args = ap.parse_args()

    if args.cmd == 'clean':
        sb = os.path.join(SANDBOX_ROOT, args.name)
        if os.path.isdir(sb):
            shutil.rmtree(sb, ignore_errors=True)
            print(json.dumps({'ok': True, 'deleted': sb}))
        else:
            print(json.dumps({'ok': True, 'deleted': False}))
        return

    if args.cmd == 'run':
        sb = sandbox_dir(args.name, args.fresh)
        ensure_dir(sb)
        summary = run_pipeline(sb, args.goal_file, refine=not args.no_refine, verify_mock=not args.no_mock)
        # write summary
        Path(os.path.join(sb, 'summary.json')).write_text(json.dumps(summary, indent=2), encoding='utf-8')
        ok = all(step.get('rc', 1) == 0 for step in summary.get('steps', []))
        print(json.dumps({'ok': ok, 'sandbox': sb, 'steps': [s['step'] for s in summary.get('steps', [])]}))
        return


if __name__ == '__main__':
    main()
