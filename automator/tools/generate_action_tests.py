#!/usr/bin/env python3
import argparse
import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
PARENT = os.path.dirname(ROOT)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

ACTIONS_DIR = os.path.join(ROOT, 'actions')
ACTIONS_PKG = 'automator.actions'
RUNS_DIR = os.environ.get('AUTOMATOR_RUNS_DIR', os.path.join(ROOT, 'runs'))
RUNS_DIR = os.path.join(RUNS_DIR, 'generated')
USE_SCHEMA_AUTOMATA = os.environ.get('AUTOMATOR_SCHEMA_AUTOMATA', '1') not in ('0','false','False')
try:
    from automator.tools import schema_automata_adapter as schema_adapt  # type: ignore
except Exception:
    schema_adapt = None  # type: ignore


def discover_actions() -> List[Tuple[str, str, Any, Any]]:
    out: List[Tuple[str, str, Any, Any]] = []
    for name in os.listdir(ACTIONS_DIR):
        if not name.endswith('.py') or name.startswith('__'):
            continue
        mod_name = name[:-3]
        try:
            mod = importlib.import_module(f'{ACTIONS_PKG}.{mod_name}')
        except Exception:
            continue
        ACTIONS = getattr(mod, 'ACTIONS', None)
        META = getattr(mod, 'ACTION_META', None)
        if not isinstance(ACTIONS, dict) or not isinstance(META, dict):
            continue
        for action_ref, handler in ACTIONS.items():
            desc = META.get(action_ref) or {}
            ver = str(desc.get('version', 'v1'))
            out.append((action_ref, ver, handler, desc))
    return out


def sample_input(schema: Dict[str, Any]) -> Dict[str, Any]:
    if USE_SCHEMA_AUTOMATA and schema_adapt is not None:
        try:
            vs = schema_adapt.vet_schema(schema)  # type: ignore[attr-defined]
            return schema_adapt.hydrate_sample(vs)  # type: ignore[attr-defined]
        except Exception:
            pass
    required = schema.get('required') or []
    props = schema.get('properties') or {}
    base: Dict[str, Any] = {}
    for key in required:
        p = props.get(key, {})
        t = p.get('type')
        if t == 'string':
            base[key] = 'example'
        elif t == 'integer':
            base[key] = max(0, int(p.get('minimum', 0)))
        elif t == 'boolean':
            base[key] = True
        elif t == 'array':
            base[key] = []
        elif t == 'object':
            base[key] = {}
        else:
            base[key] = 'example'
    return base


def build_workflow(action_ref: str, version: str, inp: Dict[str, Any]) -> Dict[str, Any]:
    # Simple 1-node workflow for deterministic actions; for file outputs, chain to files.write
    wf: Dict[str, Any] = {
        'kind': 'process',
        'version': '1',
        'metadata': {
            'name': f'gen_{action_ref.replace(".","_")}',
            'createdAt': '2025-01-01T00:00:00Z',
            'risk': 'low',
            'termination': {'maxNodes': 5, 'maxRuntimeMs': 10000, 'warnAtPct': 90}
        },
        'nodes': [
            {'id': 'call', 'actionRef': action_ref, 'schemaVersion': version, 'input': inp}
        ]
    }
    return wf


def write_yaml(path: str, data: Dict[str, Any]) -> None:
    try:
        import yaml  # type: ignore
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')
    except Exception:
        Path(path).write_text(json.dumps(data, indent=2), encoding='utf-8')


def main() -> None:
    ap = argparse.ArgumentParser(description='Generate golden test workflows for all actions')
    ap.add_argument('--out', default=RUNS_DIR)
    args = ap.parse_args()

    actions = discover_actions()
    out_dir = os.path.abspath(args.out)
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    count = 0
    for action_ref, ver, handler, meta in actions:
        # Skip non-deterministic examples (e.g., timer returning timestamp)
        if action_ref == 'plugin.core.timer':
            continue
        inp = sample_input(meta.get('inputSchema', {'type': 'object'}))
        wf = build_workflow(action_ref, ver, inp)
        filename = f'test_{action_ref.replace(".","_")}.yaml'
        write_yaml(os.path.join(out_dir, filename), wf)
        count += 1
    print(json.dumps({'ok': True, 'generated': count, 'dir': out_dir}))


if __name__ == '__main__':
    main()
