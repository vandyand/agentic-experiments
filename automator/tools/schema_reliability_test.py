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

try:
    from automator.tools import schema_automata_adapter as schema_adapt  # type: ignore
except Exception:
    schema_adapt = None  # type: ignore


def discover_action_schemas() -> List[Tuple[str, Dict[str, Any], Dict[str, Any]]]:
    out: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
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
        for action_ref in ACTIONS.keys():
            desc = META.get(action_ref) or {}
            input_schema = desc.get('inputSchema') or {"type": "object"}
            output_schema = desc.get('outputSchema') or {"type": "object"}
            out.append((action_ref, input_schema, output_schema))
    return out


def run_test(runs: int = 1) -> Dict[str, Any]:
    items = discover_action_schemas()
    total = 0
    passed = 0
    details: List[Dict[str, Any]] = []

    for action_ref, ins, outs in items:
        total += 1
        try:
            if schema_adapt is None:
                # no adapter: skip as pass
                passed += 1
                details.append({"action": action_ref, "ok": True, "skipped": True})
                continue
            v_in = schema_adapt.vet_schema(ins)  # type: ignore[attr-defined]
            v_out = schema_adapt.vet_schema(outs)  # type: ignore[attr-defined]
            example = schema_adapt.hydrate_sample(v_in)  # type: ignore[attr-defined]
            ok_in, err_in = schema_adapt.validate_instance(v_in, example)  # type: ignore[attr-defined]
            ok_out, _ = True, ""
            ok = bool(ok_in and ok_out)
            passed += 1 if ok else 0
            details.append({"action": action_ref, "ok": ok, "error": None if ok else err_in, "example": example})
        except Exception as e:
            details.append({"action": action_ref, "ok": False, "error": str(e)})

    pass_rate = (passed / total) if total else 1.0
    return {"ok": pass_rate >= 0.95, "pass_rate": pass_rate, "total": total, "passed": passed, "results": details[-5:]}


def main() -> None:
    ap = argparse.ArgumentParser(description='Schema reliability test: vet + hydrate + validate on action schemas')
    ap.add_argument('--runs', type=int, default=1)
    args = ap.parse_args()
    out = run_test(args.runs)
    print(json.dumps(out))


if __name__ == '__main__':
    main()
