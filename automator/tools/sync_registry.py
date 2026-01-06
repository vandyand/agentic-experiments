#!/usr/bin/env python3
import argparse
import importlib
import json
import os
import sys
from typing import Any, Dict
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(__file__))
PARENT = os.path.dirname(ROOT)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

ACTIONS_PKG = 'automator.actions'
REGISTRY_DIR = os.path.join(ROOT, 'registry')


def discover_action_meta() -> Dict[str, Dict[str, Any]]:
    meta: Dict[str, Dict[str, Any]] = {}
    for name in os.listdir(os.path.join(ROOT, 'actions')):
        if not name.endswith('.py') or name.startswith('__'):
            continue
        mod_name = name[:-3]
        try:
            mod = importlib.import_module(f'{ACTIONS_PKG}.{mod_name}')
        except Exception:
            continue
        m = getattr(mod, 'ACTION_META', None)
        if not isinstance(m, dict):
            continue
        for action_ref, desc in m.items():
            if not isinstance(desc, dict):
                continue
            version = str(desc.get('version') or 'v1')
            meta[(action_ref, version)] = desc
    return meta  # type: ignore


def write_registry_entry(action_ref: str, version: str, desc: Dict[str, Any]) -> None:
    parts = action_ref.split('.')
    if len(parts) < 3:
        return
    plugin = '.'.join(parts[:2])
    action = parts[2]
    path = os.path.join(REGISTRY_DIR, f'{plugin}.{action}.{version}.json')
    doc = {
        'kind': 'plugin',
        'name': plugin,
        'versions': {
            action: {
                version: {
                    'title': desc.get('title') or action_ref,
                    'requiredPermissions': desc.get('requiredPermissions') or [],
                    'inputSchema': desc.get('inputSchema') or {'type': 'object'},
                    'outputSchema': desc.get('outputSchema') or {'type': 'object'},
                    'drift': {'strictMode': bool(desc.get('strictMode', False))},
                }
            }
        }
    }
    Path(path).write_text(json.dumps(doc, indent=2), encoding='utf-8')


def main() -> None:
    ap = argparse.ArgumentParser(description='Sync registry entries from action modules ACTION_META')
    ap.add_argument('--write', action='store_true', help='Write files (default true)')
    args = ap.parse_args()

    meta = discover_action_meta()
    for (action_ref, version), desc in meta.items():
        write_registry_entry(action_ref, version, desc)
    print(json.dumps({'ok': True, 'count': len(meta)}))


if __name__ == '__main__':
    main()
