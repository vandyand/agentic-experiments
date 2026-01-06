#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = os.path.dirname(os.path.dirname(__file__))
PARENT = os.path.dirname(ROOT)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

from automator.tools.validator import validate_against_schema  # type: ignore
from automator.tools.validator import load_registry as _load_registry  # type: ignore
from automator.tools.validator import get_action_meta as _get_action_meta  # type: ignore

# Reuse JSON-only LLM caller
try:
    from automator.tools.schema_agent import llm_complete as _json_llm_complete  # type: ignore
except Exception:
    _json_llm_complete = None

IR_SCHEMA_PATH = os.path.join(ROOT, 'schemas', 'ir.v1.json')

SYSTEM = (
    "You are a JSON-only compiler. Output STRICT JSON only.\n"
    "Given a minimal DSL description of a workflow, return a valid IR object (kind=process).\n"
    "The returned JSON MUST match this top-level shape: {\n"
    "  \"kind\": \"process\",\n"
    "  \"version\": \"1\",\n"
    "  \"metadata\": { \"name\": <string>, \"createdAt\": <ISO-8601>, \"risk\": \"low\", \"termination\": { \"maxNodes\": 10, \"maxRuntimeMs\": 60000 } },\n"
    "  \"nodes\": [ { \"id\": <string>, \"actionRef\": <plugin.action string>, \"schemaVersion\": \"v1\", \"input\": <object>, \"dependsOn\": [<ids>] } ... ]\n"
    "}\n"
    "Ensure every node has id, actionRef, schemaVersion, input. Use schemaVersion=\"v1\".\n"
)

PROMPT = (
    "{system}\n\nDSL:\n{dsl}\n\nReturn ONLY the IR JSON (start with '{{', end with '}}')."
)


def compile_with_llm(dsl_text: str) -> Dict[str, Any]:
    if _json_llm_complete is None:
        return {}
    out = _json_llm_complete(os.environ.get('COMPILER_MODEL', 'openrouter/openai/gpt-4o-mini'), PROMPT.format(system=SYSTEM, dsl=dsl_text), timeout=180)
    try:
        start = out.find('{'); end = out.rfind('}')
        data: Dict[str, Any] = json.loads(out[start:end+1]) if start >= 0 and end > start else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def precheck_ir(ir: Dict[str, Any], registry: Dict, ir_schema: Dict[str, Any], allow_unknown: bool = False) -> Dict[str, Any]:
    errs = []
    # IR schema
    errs += validate_against_schema(ir, ir_schema)
    nodes = ir.get('nodes') if isinstance(ir, dict) else None
    if not isinstance(nodes, list):
        errs.append('nodes must be list')
        return {'ok': False, 'errors': errs}
    # Node minima and referenced outputs
    id_to_meta = {}
    unknowns = []
    for n in nodes:
        if not isinstance(n, dict):
            errs.append('node not object')
            continue
        for req in ('id','actionRef','schemaVersion','input'):
            if req not in n:
                errs.append(f"node {n.get('id')} missing {req}")
        try:
            meta = _get_action_meta(registry, n['actionRef'], n['schemaVersion'])
            id_to_meta[n['id']] = meta
        except Exception:
            if allow_unknown:
                unknowns.append({'actionRef': n.get('actionRef'), 'version': n.get('schemaVersion','v1')})
            else:
                errs.append(f"unknown action {n.get('actionRef')}:{n.get('schemaVersion')}")
    # Simple $ref check: $.nodes.X.output.Y must exist in outputSchema.properties
    def walk(obj: Any):
        if isinstance(obj, dict):
            if set(obj.keys()) == {'$ref'} and isinstance(obj['$ref'], str):
                ref = obj['$ref']
                parts = ref.split('.')
                if len(parts) >= 5 and parts[0] == '$' and parts[1] == 'nodes' and parts[3] == 'output':
                    ref_id = parts[2]
                    ref_field = parts[4]
                    if ref_id not in id_to_meta:
                        errs.append(f"$ref to unknown node {ref_id}")
                    else:
                        out_schema = id_to_meta[ref_id].get('outputSchema') or {}
                        props = (out_schema.get('properties') or {})
                        addl = out_schema.get('additionalProperties', True)
                        if ref_field not in props and not addl:
                            errs.append(f"$ref field not in outputSchema: {ref}")
            else:
                for v in obj.values():
                    walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
    for n in nodes:
        walk(n.get('input'))
    result = {'ok': len(errs) == 0, 'errors': errs}
    if unknowns:
        result['unknown'] = unknowns
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description='Compile DSL to IR with structured LLM output and prechecks')
    ap.add_argument('--dsl-file', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--format', choices=['yaml','json'], default='yaml')
    ap.add_argument('--allow-unknown', action='store_true', help='Allow unknown actions and report them without failing')
    args = ap.parse_args()

    dsl_text = Path(args.dsl_file).read_text(encoding='utf-8')
    ir = compile_with_llm(dsl_text)
    if not ir:
        print('{"error":"compile_failed"}')
        raise SystemExit(3)
    ir_schema = json.loads(Path(IR_SCHEMA_PATH).read_text(encoding='utf-8'))
    registry = _load_registry(os.path.join(ROOT, 'registry'))
    chk = precheck_ir(ir, registry, ir_schema, allow_unknown=bool(args.allow_unknown))
    if not chk.get('ok'):
        print(json.dumps({'error':'precheck_failed','errors':chk.get('errors')}))
        raise SystemExit(4)
    # Enqueue unknown actions for later autosynthesis
    unknown = chk.get('unknown') or []
    if unknown:
        from pathlib import Path as _P
        import time as _t, json as _j
        backlog_dir = os.path.join(ROOT, 'backlog')
        os.makedirs(backlog_dir, exist_ok=True)
        backlog_actions = os.path.join(backlog_dir, 'actions.jsonl')
        with open(backlog_actions, 'a', encoding='utf-8') as f:
            for u in unknown:
                ar = u.get('actionRef') or ''
                parts = ar.split('.')
                if len(parts) < 3:
                    continue
                plugin = '.'.join(parts[:2]); action = parts[2]
                entry = {
                    'id': int(_t.time()*1000),
                    'plugin': plugin,
                    'action': action,
                    'version': u.get('version') or 'v1',
                    'title': f'Proposed action {ar}',
                    'rationale': 'Encountered during DSL compile',
                    'status': 'queued',
                    'proposedBy': 'dsl-compile',
                    'createdAt': _P('/').joinpath().as_posix(),
                    'inputSchema': {'type':'object','additionalProperties': True},
                    'outputSchema': {'type':'object','additionalProperties': True},
                }
                f.write(_j.dumps(entry) + "\n")
    # Write IR
    try:
        import yaml  # type: ignore
        if args.format == 'yaml':
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(yaml.safe_dump(ir, sort_keys=False), encoding='utf-8')
        else:
            Path(args.out).write_text(json.dumps(ir, indent=2), encoding='utf-8')
    except Exception:
        Path(args.out).write_text(json.dumps(ir, indent=2), encoding='utf-8')
    print(json.dumps({'ok': True, 'ir_path': args.out}))


if __name__ == '__main__':
    main()
