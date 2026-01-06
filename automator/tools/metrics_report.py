#!/usr/bin/env python3
import argparse
import json
import os
from typing import Dict, Any

ROOT = os.path.dirname(os.path.dirname(__file__))
RUNS_DIR = os.path.join(ROOT, 'runs')
METRICS = os.path.join(RUNS_DIR, 'metrics.jsonl')


def compute() -> Dict[str, Any]:
    action_stats: Dict[str, Dict[str, int]] = {}
    workflow_stats: Dict[str, Dict[str, int]] = {}
    try:
        with open(METRICS, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                if ev.get('type') == 'node_result':
                    key = f"{ev.get('actionRef')}:{ev.get('schemaVersion')}"
                    s = action_stats.setdefault(key, {'ok': 0, 'fail': 0})
                    if ev.get('ok'):
                        s['ok'] += 1
                    else:
                        s['fail'] += 1
                if ev.get('type') == 'workflow_result':
                    w = ev.get('workflow')
                    s2 = workflow_stats.setdefault(w, {'ok': 0, 'fail': 0})
                    if ev.get('ok'):
                        s2['ok'] += 1
                    else:
                        s2['fail'] += 1
    except Exception:
        pass
    return {'actions': action_stats, 'workflows': workflow_stats}


def main() -> None:
    ap = argparse.ArgumentParser(description='Compute pass/fail rates by action/workflow from metrics.jsonl')
    args = ap.parse_args()
    out = compute()
    print(json.dumps(out))


if __name__ == '__main__':
    main()
