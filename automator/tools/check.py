#!/usr/bin/env python3
import argparse
import json
import os
from typing import Any, Dict, List

try:
    import yaml  # type: ignore
except Exception:
    yaml = None

try:
    from jsonpath_ng import parse as jsonpath_parse  # type: ignore
except Exception:
    jsonpath_parse = None

ROOT = os.path.dirname(os.path.dirname(__file__))


def load_yaml_or_json(path: str) -> Any:
    with open(path, 'r', encoding='utf-8') as f:
        if path.endswith(('.yml', '.yaml')):
            if yaml is None:
                raise RuntimeError('YAML support not available. Install PyYAML or use JSON.')
            return yaml.safe_load(f)
        return json.load(f)


def collect_action_refs(ir: Dict[str, Any]) -> List[str]:
    return [n.get('actionRef') for n in (ir.get('nodes') or []) if isinstance(n, dict)]


def check_required_actions(ir: Dict[str, Any], required: List[str], violations: List[str]) -> None:
    if not required:
        return
    present = set([r for r in collect_action_refs(ir) if r])
    for r in required:
        if r not in present:
            violations.append(f"Missing required actionRef: {r}")


def check_expected_artifacts(spec: Dict[str, Any], violations: List[str]) -> None:
    for art in spec.get('expectedArtifacts') or []:
        p = art['path']
        if not os.path.exists(p):
            violations.append(f"Expected artifact missing: {p}")
            continue
        ms = int(art.get('minSizeBytes') or 0)
        if ms > 0:
            sz = os.path.getsize(p)
            if sz < ms:
                violations.append(f"Artifact too small: {p} size={sz} < {ms}")


def _jsonpath_values(obj: Any, expr: str) -> List[Any]:
    if jsonpath_parse is None:
        raise RuntimeError('jsonpath-ng not installed; required for jsonInvariants checks')
    matches = jsonpath_parse(expr).find(obj)
    return [m.value for m in matches]


def check_json_invariants(spec: Dict[str, Any], violations: List[str]) -> None:
    for inv in spec.get('jsonInvariants') or []:
        path = inv['path']
        if not os.path.exists(path):
            violations.append(f"Invariant path missing: {path}")
            continue
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            violations.append(f"Invariant file not JSON: {path}: {e}")
            continue
        values = _jsonpath_values(data, inv['jsonpath'])
        op = inv['op']
        val = inv.get('value')
        if op == 'count_gte':
            if len(values) < int(val):
                violations.append(f"jsonpath count {len(values)} < {val} for {inv['jsonpath']}")
        elif op == 'count_eq':
            if len(values) != int(val):
                violations.append(f"jsonpath count {len(values)} != {val} for {inv['jsonpath']}")
        elif op == 'value_gte':
            if not values or not isinstance(values[0], (int, float)) or values[0] < float(val):
                violations.append(f"jsonpath value {values[0] if values else None} < {val} for {inv['jsonpath']}")
        elif op == 'value_eq':
            if not values or values[0] != val:
                violations.append(f"jsonpath value {values[0] if values else None} != {val} for {inv['jsonpath']}")


def compute_score(violations: List[str]) -> float:
    return max(0.0, 1.0 - 0.1 * len(violations))


def main() -> None:
    ap = argparse.ArgumentParser(description='Check a workflow against a goal spec')
    ap.add_argument('workflow', help='Workflow IR (yaml/json)')
    ap.add_argument('--spec', required=True, help='Goal spec JSON')
    args = ap.parse_args()

    ir = load_yaml_or_json(args.workflow)
    spec = load_yaml_or_json(args.spec)

    violations: List[str] = []
    # Static checks
    check_required_actions(ir, spec.get('requiredActions') or [], violations)
    # Artifact and JSON invariants checks (assume run already produced outputs)
    check_expected_artifacts(spec, violations)
    check_json_invariants(spec, violations)

    compliant = len(violations) == 0
    result = {
        'compliant': compliant,
        'score': compute_score(violations),
        'violations': violations,
    }
    print(json.dumps(result))
    # non-zero exit if not compliant
    raise SystemExit(0 if compliant else 3)


if __name__ == '__main__':
    main()
