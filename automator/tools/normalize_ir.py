#!/usr/bin/env python3
import argparse
import importlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

try:
    import yaml  # type: ignore
except Exception:
    yaml = None

ROOT = os.path.dirname(os.path.dirname(__file__))
PARENT = os.path.dirname(ROOT)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

REGISTRY_DIR = os.path.join(ROOT, 'registry')


def read_ir(path: str) -> Dict[str, Any]:
    text = Path(path).read_text(encoding='utf-8')
    if (path.endswith('.yaml') or path.endswith('.yml')) and yaml is not None:
        return yaml.safe_load(text)
    return json.loads(text)


def write_ir(path: str, data: Dict[str, Any]) -> None:
    if (path.endswith('.yaml') or path.endswith('.yml')) and yaml is not None:
        Path(path).write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')
    else:
        Path(path).write_text(json.dumps(data, indent=2), encoding='utf-8')


def load_registry_meta() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    try:
        for name in os.listdir(REGISTRY_DIR):
            if not name.endswith('.json'):
                continue
            p = os.path.join(REGISTRY_DIR, name)
            try:
                doc = json.loads(Path(p).read_text(encoding='utf-8'))
            except Exception:
                continue
            plugin = doc.get('name')
            versions = doc.get('versions') or {}
            if not isinstance(plugin, str) or not isinstance(versions, dict):
                continue
            for action, vermap in versions.items():
                if not isinstance(vermap, dict):
                    continue
                meta = vermap.get('v1') or (list(vermap.values())[0] if vermap else {})
                if isinstance(meta, dict):
                    out[f"{plugin}.{action}"] = meta
    except Exception:
        pass
    return out


# Supports {{nodes.2.output}}, {{ nodes[2].output }}, and optional .field
REF_PATTERNS = [
    r"^\{\{\s*nodes\.(?P<id>[^}\s]+)\.output(?:\.(?P<field>[^}\s]+))?\s*\}\}$",
    r"^\{\{\s*nodes\[(?P<id>[^\]]+)\]\.output(?:\.(?P<field>[^}\s]+))?\s*\}\}$",
]
REF_RES = [re.compile(p) for p in REF_PATTERNS]


def pick_output_field(action_ref: str, meta: Dict[str, Any]) -> str:
    # Special-cases for common actions
    if action_ref == 'plugin.http.get':
        return 'body'
    if action_ref == 'plugin.transform.jq':
        return 'result'
    if action_ref == 'plugin.core.echo':
        return 'message'
    out_schema = (meta or {}).get('outputSchema') or {}
    req = out_schema.get('required') or []
    props = out_schema.get('properties') or {}
    if isinstance(req, list) and req:
        return str(req[0])
    if isinstance(props, dict) and props:
        return next(iter(props.keys()))
    # fallback heuristics
    return 'text'


def normalize(path: str) -> Tuple[bool, str]:
    ir = read_ir(path)
    if not isinstance(ir, dict):
        return False, 'IR is not object'
    nodes: List[Dict[str, Any]] = ir.get('nodes') or []
    id_to_node = {n.get('id'): n for n in nodes if isinstance(n, dict)}
    meta_map = load_registry_meta()
    changed = False

    def transform_value(v: Any) -> Any:
        nonlocal changed
        if isinstance(v, str):
            m = None
            for rx in REF_RES:
                mm = rx.match(v)
                if mm:
                    m = mm
                    break
            if m:
                nid = m.group('id')
                field = m.group('field')
                if not field:
                    # infer from producer action's output schema
                    prod = id_to_node.get(nid) or {}
                    ar = prod.get('actionRef')
                    field = pick_output_field(str(ar), meta_map.get(str(ar), {})) if ar else 'text'
                changed = True
                return {"$ref": f"$.nodes.{nid}.output.{field}"}
        if isinstance(v, dict):
            return {k: transform_value(v[k]) for k in v.keys()}
        if isinstance(v, list):
            return [transform_value(x) for x in v]
        return v

    for n in nodes:
        if not isinstance(n, dict):
            continue
        if 'input' in n and isinstance(n['input'], dict):
            # Convert template strings like {{...}} in any input field to $ref of immediate predecessor output
            inp_conv = {}
            deps = n.get('dependsOn') or []
            prev_id = str(deps[0]) if deps else None
            prev_node = id_to_node.get(prev_id) if prev_id else None
            prev_action = prev_node.get('actionRef') if isinstance(prev_node, dict) else None
            for k, v in n['input'].items():
                if isinstance(v, str) and '{{' in v and '}}' in v and prev_id and prev_action:
                    field = pick_output_field(str(prev_action), meta_map.get(str(prev_action), {}))
                    inp_conv[k] = {"$ref": f"$.nodes.{prev_id}.output.{field}"}
                    changed = True
                else:
                    inp_conv[k] = transform_value(v)
            n['input'] = inp_conv
        # Fix jq input key name(s)
        if n.get('actionRef') == 'plugin.transform.jq' and isinstance(n.get('input'), dict):
            inp = n['input']
            # Canonicalize keys: only {'data','expression'} allowed
            # Migrate synonyms
            if 'jq' in inp and 'expression' not in inp:
                inp['expression'] = inp.pop('jq'); changed = True
            if 'query' in inp and 'expression' not in inp:
                inp['expression'] = inp.pop('query'); changed = True
            if 'source' in inp and 'data' not in inp:
                inp['data'] = inp.pop('source'); changed = True
            # Drop unexpected keys
            for k in list(inp.keys()):
                if k not in ('data','expression'):
                    inp.pop(k); changed = True
            # Ensure expression starts with '.'
            if isinstance(inp.get('expression'), str) and not inp['expression'].startswith('.'):
                inp['expression'] = '.' + inp['expression']; changed = True
            # If data $ref points to http.get status, switch to body
            dv = inp.get('data')
            if isinstance(dv, dict) and set(dv.keys()) == {'$ref'} and isinstance(dv['$ref'], str):
                ref = dv['$ref']
                parts = ref.split('.')
                if len(parts) >= 5 and parts[0] == '$' and parts[1] == 'nodes' and parts[3] == 'output':
                    ref_id = parts[2]
                    ref_field = parts[4]
                    prod = id_to_node.get(ref_id) or {}
                    if prod.get('actionRef') == 'plugin.http.get' and ref_field == 'status':
                        inp['data'] = {"$ref": f"$.nodes.{ref_id}.output.body"}
                        changed = True
            # If data is missing or not a $ref, try to bind to the immediate predecessor's output.body
            dv = inp.get('data')
            if not (isinstance(dv, dict) and set(dv.keys()) == {'$ref'}):
                deps = n.get('dependsOn') or []
                if deps:
                    dep_id = str(deps[0])
                    # find index for dep_id
                    dep_idx = None
                    for idx2, n2 in enumerate(nodes):
                        if isinstance(n2, dict) and str(n2.get('id')) == dep_id:
                            dep_idx = idx2; break
                    if dep_idx is not None:
                        # Default to .output.body
                        inp['data'] = {"$ref": f"$.nodes.{dep_id}.output.body"}
                        changed = True
        # Fix files.write path key
        if n.get('actionRef') == 'plugin.files.write' and isinstance(n.get('input'), dict):
            if 'filePath' in n['input'] and 'path' not in n['input']:
                n['input']['path'] = n['input'].pop('filePath')
                changed = True
        # Wikipedia opensearch -> query API rewrite for stability
        if n.get('actionRef') == 'plugin.http.get' and isinstance(n.get('input'), dict):
            u = n['input'].get('url')
            if isinstance(u, str) and 'w/api.php' in u and 'action=opensearch' in u:
                import urllib.parse as _up
                parsed = _up.urlparse(u)
                qs = _up.parse_qs(parsed.query)
                srch = qs.get('search', [''])[0]
                if srch:
                    new_q = _up.urlencode({'action': 'query', 'list': 'search', 'srsearch': srch, 'format': 'json'})
                    new_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}?{new_q}"
                    n['input']['url'] = new_url
                    changed = True
                    # Also adjust immediate child jq node expression to query.search path
                    for n2 in nodes:
                        if isinstance(n2, dict) and n2.get('actionRef') == 'plugin.transform.jq':
                            deps2 = n2.get('dependsOn') or []
                            if deps2 and str(deps2[0]) == str(n.get('id')) and isinstance(n2.get('input'), dict):
                                expr = n2['input'].get('expression')
                                if isinstance(expr, str):
                                    n2['input']['expression'] = '.query.search[0].title'
                                    changed = True

    if changed:
        write_ir(path, ir)
    return True, 'OK' if changed else 'NO_CHANGES'


def main() -> None:
    ap = argparse.ArgumentParser(description='Normalize IR: convert {{nodes.X.output[.f]}} into $ref')
    ap.add_argument('workflow', help='Path to IR (yaml/json)')
    args = ap.parse_args()
    ok, msg = normalize(os.path.abspath(args.workflow))
    print(json.dumps({'ok': ok, 'msg': msg}))


if __name__ == '__main__':
    main()
