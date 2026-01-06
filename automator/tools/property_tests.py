#!/usr/bin/env python3
import argparse
import importlib
import json
import os
import sys
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
PARENT = os.path.dirname(ROOT)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

from automator.tools.validator import validate_against_schema  # type: ignore

ACTIONS_DIR = os.path.join(ROOT, 'actions')
ACTIONS_PKG = 'automator.actions'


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


def sample_inputs_for_schema(schema: Dict[str, Any]) -> List[Dict[str, Any]]:
    # Generate a small deterministic set of valid inputs based on JSON Schema subset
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
    samples = [base]
    # Add one variant when possible
    for key, p in props.items():
        if key in required:
            continue
        t = p.get('type')
        variant = dict(base)
        if t == 'string':
            variant[key] = 'alt'
        elif t == 'integer':
            variant[key] = max(1, int(p.get('minimum', 0)))
        elif t == 'boolean':
            variant[key] = False
        elif t == 'array':
            variant[key] = []
        elif t == 'object':
            variant[key] = {}
        else:
            continue
        samples.append(variant)
    return samples[:3]


def run_property_tests() -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []
    actions = discover_actions()
    for action_ref, ver, handler, meta in actions:
        in_schema = meta.get('inputSchema', {'type': 'object'})
        out_schema = meta.get('outputSchema', {'type': 'object'})
        # Action-specific input overrides for deterministic validity
        if action_ref == 'plugin.files.write':
            prop_dir = os.path.join(ROOT, 'runs', 'property')
            os.makedirs(prop_dir, exist_ok=True)
            inputs = [
                {"path": os.path.join(prop_dir, 'files_write_1.txt'), "content": "x", "overwrite": True},
                {"path": os.path.join(prop_dir, 'files_write_2.txt'), "content": "y", "overwrite": True},
            ]
        elif action_ref == 'plugin.xml.extract_data':
            inputs = [{"text": "<root><a>1</a><b>2</b></root>"}]
        elif action_ref == 'plugin.transform.strip_html':
            inputs = [{"text": "<p>Hello</p>"}]
        else:
            inputs = sample_inputs_for_schema(in_schema)
        passes = 0
        attempts = 0
        for inp in inputs:
            attempts += 1
            try:
                out = handler({'id': 't', 'actionRef': action_ref, 'schemaVersion': ver}, inp)
                errs = validate_against_schema(out, out_schema)
                if errs:
                    results.append({'action': action_ref, 'version': ver, 'input': inp, 'ok': False, 'error': 'output_schema', 'details': errs})
                else:
                    passes += 1
            except Exception as e:
                results.append({'action': action_ref, 'version': ver, 'input': inp, 'ok': False, 'error': 'exception', 'details': str(e)})
        results.append({'action': action_ref, 'version': ver, 'summary': {'attempts': attempts, 'passes': passes}})
    summary = {
        'actions': len(actions),
        'failures': sum(1 for r in results if not r.get('ok', True) and 'summary' not in r),
    }
    return {'summary': summary, 'results': results}


def main() -> None:
    ap = argparse.ArgumentParser(description='Run property tests for all actions discovered via ACTION_META')
    args = ap.parse_args()
    out = run_property_tests()
    print(json.dumps(out))
    # Non-zero exit if any failures
    if out['summary']['failures'] > 0:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
