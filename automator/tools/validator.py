#!/usr/bin/env python3
import json, sys, os, argparse
try:
    import yaml  # optional YAML support
except Exception:
    yaml = None
from typing import Dict, Any, List, Set, Tuple

# Minimal JSON object validator for subset we need (type=object, required, properties)
def validate_against_schema(data: Any, schema: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    t = schema.get("type")
    # Allow $ref placeholder used for data bindings
    if isinstance(data, dict) and set(data.keys()) == {"$ref"} and isinstance(data["$ref"], str):
        return errors
    if t == "object":
        if not isinstance(data, dict):
            errors.append(f"Expected object, got {type(data).__name__}")
            return errors
        required = schema.get("required", [])
        for key in required:
            if key not in data:
                errors.append(f"Missing required field '{key}'")
        props = schema.get("properties", {})
        for k, v in data.items():
            if k in props:
                errors.extend(validate_against_schema(v, props[k]))
        # additionalProperties: false check
        if schema.get("additionalProperties") is False:
            allowed = set(props.keys())
            extras = [k for k in data.keys() if k not in allowed]
            if extras:
                errors.append(f"Unexpected properties: {extras}")
    elif t == "string":
        if not isinstance(data, str):
            errors.append(f"Expected string, got {type(data).__name__}")
    elif t == "integer":
        if not isinstance(data, int):
            errors.append(f"Expected integer, got {type(data).__name__}")
        if "minimum" in schema and isinstance(data, int) and data < schema["minimum"]:
            errors.append(f"Integer below minimum {schema['minimum']}")
    elif t == "boolean":
        if not isinstance(data, bool):
            errors.append(f"Expected boolean, got {type(data).__name__}")
    elif t == "array":
        if not isinstance(data, list):
            errors.append(f"Expected array, got {type(data).__name__}")
        else:
            items_schema = schema.get("items")
            if isinstance(items_schema, dict):
                for idx, item in enumerate(data):
                    sub = validate_against_schema(item, items_schema)
                    errors.extend([f"items[{idx}]: {e}" for e in sub])
    elif t is None:
        # Allow unspecified type
        pass
    else:
        # Other types not implemented for PoC
        pass
    return errors


def load_registry(registry_dir: str) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    registry: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for fname in os.listdir(registry_dir):
        if not fname.endswith('.json'):
            continue
        with open(os.path.join(registry_dir, fname), 'r') as f:
            doc = json.load(f)
        name = doc.get('name')
        versions = doc.get('versions', {})
        for action, vers in versions.items():
            for ver, meta in vers.items():
                registry[(name, action, ver)] = meta
    return registry


def topo_sort(nodes: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    # Kahn's algorithm
    id_to_node = {n['id']: n for n in nodes}
    indeg: Dict[str, int] = {n['id']: 0 for n in nodes}
    for n in nodes:
        for d in n.get('dependsOn', []) or []:
            indeg[n['id']] += 1
    q: List[str] = [nid for nid, deg in indeg.items() if deg == 0]
    order: List[str] = []
    while q:
        cur = q.pop(0)
        order.append(cur)
        for n in nodes:
            if cur in (n.get('dependsOn') or []):
                indeg[n['id']] -= 1
                if indeg[n['id']] == 0:
                    q.append(n['id'])
    cycles = [nid for nid, deg in indeg.items() if deg > 0]
    return order, cycles


def reachable_nodes(nodes: List[Dict[str, Any]], roots: List[str]) -> Set[str]:
    id_to_deps = {n['id']: (n.get('dependsOn') or []) for n in nodes}
    rev_adj: Dict[str, List[str]] = {n['id']: [] for n in nodes}
    for nid, deps in id_to_deps.items():
        for d in deps:
            rev_adj[d].append(nid)
    seen: Set[str] = set()
    stack: List[str] = list(roots)
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        for nxt in rev_adj.get(cur, []):
            stack.append(nxt)
    return seen


def get_action_meta(registry: Dict[Tuple[str, str, str], Dict[str, Any]], action_ref: str, schema_version: str) -> Dict[str, Any]:
    # actionRef like plugin.files.write
    parts = action_ref.split('.')
    if len(parts) < 3:
        raise ValueError(f"Invalid actionRef: {action_ref}")
    plugin = '.'.join(parts[:2])
    action = parts[2]
    key = (plugin, action, schema_version)
    if key not in registry:
        raise KeyError(f"Action not found in registry: {key}")
    return registry[key]


def structural_subtype_satisfied(src_schema: Dict[str, Any], dst_schema: Dict[str, Any]) -> bool:
    """Return True if values conforming to src_schema are always valid for dst_schema.

    Handles object/array primitives, required subsets, and property-wise compatibility.
    """
    s_type = src_schema.get('type')
    d_type = dst_schema.get('type')
    # If dst has no type, accept
    if d_type is None:
        return True
    if s_type is None:
        # Unknown source type, be conservative: require dst also None
        return d_type is None
    if d_type != s_type:
        return False
    if d_type == 'object':
        s_props = src_schema.get('properties') or {}
        d_props = dst_schema.get('properties') or {}
        s_req = set(src_schema.get('required', []) or [])
        d_req = set(dst_schema.get('required', []) or [])
        # src must provide at least required fields of dst (either require them or at least define them)
        if not d_req.issubset(set(s_props.keys()) | s_req):
            return False
        # For overlapping properties, ensure structural compatibility recursively
        for key, d_ps in d_props.items():
            if key in s_props:
                if not structural_subtype_satisfied(s_props[key], d_ps):
                    return False
        # additionalProperties: if dst forbids extras, src must not allow fields unknown to dst
        if dst_schema.get('additionalProperties') is False:
            # Allow if src has no extra properties beyond dst's keys
            s_keys = set(s_props.keys())
            d_keys = set(d_props.keys())
            if not s_keys.issubset(d_keys):
                return False
        return True
    if d_type == 'array':
        s_items = src_schema.get('items') or {}
        d_items = dst_schema.get('items') or {}
        if isinstance(s_items, dict) and isinstance(d_items, dict):
            return structural_subtype_satisfied(s_items, d_items)
        return True
    # primitives must match type already
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ir', help='Path to IR JSON')
    ap.add_argument('--registry', default=os.path.join(os.path.dirname(__file__), '..', 'registry'), help='Registry directory')
    ap.add_argument('--mode', choices=['explore','verify','prod'], default=os.environ.get('AUTOMATOR_MODE','explore'))
    args = ap.parse_args()

    with open(args.ir, 'r') as f:
        if args.ir.endswith(('.yml', '.yaml')):
            if yaml is None:
                print('YAML support not available. Install PyYAML or use JSON.')
                sys.exit(1)
            ir = yaml.safe_load(f)
        else:
            ir = json.load(f)

    # IR schema validation (minimal subset)
    schema_path = os.path.join(os.path.dirname(__file__), '..', 'schemas', 'ir.v1.json')
    with open(schema_path, 'r') as f:
        ir_schema = json.load(f)
    ir_errors = validate_against_schema(ir, ir_schema)
    if ir_errors:
        print('IR_SCHEMA_ERRORS:')
        for e in ir_errors:
            print('-', e)
        sys.exit(2)

    nodes = ir['nodes']

    # DAG cycle check
    order, cycles = topo_sort(nodes)
    if cycles:
        print('DAG_ERROR: cycle detected involving nodes:', ', '.join(cycles))
        sys.exit(3)

    # Reachability
    entry_nodes = ir['metadata'].get('entryNodes')
    if entry_nodes:
        roots = entry_nodes
    else:
        roots = [n['id'] for n in nodes if not n.get('dependsOn')]
    reach = reachable_nodes(nodes, roots)
    all_ids = {n['id'] for n in nodes}
    orphans = sorted(all_ids - set(roots) - reach)
    if orphans:
        print('DAG_ERROR: orphan nodes not reachable from roots:', ', '.join(orphans))
        sys.exit(4)

    # Termination bounds
    max_nodes = ir['metadata']['termination']['maxNodes']
    if len(nodes) > max_nodes:
        print(f'TERMINATION_ERROR: node count {len(nodes)} exceeds maxNodes {max_nodes}')
        sys.exit(5)

    # Registry
    registry = load_registry(os.path.abspath(args.registry))

    # Validate inputs against their action schemas and $ref structural compatibility
    id_to_meta = {}
    for node in nodes:
        meta = get_action_meta(registry, node['actionRef'], node['schemaVersion'])
        in_schema = meta.get('inputSchema', {"type": "object"})
        if 'input' not in node:
            print(f"IR_SCHEMA_ERRORS:\n- node {node.get('id')} missing 'input'")
            sys.exit(2)
        in_errs = validate_against_schema(node['input'], in_schema)
        if in_errs:
            print(f'INPUT_SCHEMA_ERROR in node {node["id"]}:')
            for e in in_errs:
                print('-', e)
            sys.exit(6)
        id_to_meta[node['id']] = meta

    # Structural $ref compatibility: ensure producer output type structurally satisfies the expected input schema at that position
    def resolve_ref_schema(ref: str) -> Tuple[Dict[str, Any], str]:
        parts = ref.split('.')
        if len(parts) >= 5 and parts[0] == '$' and parts[1] == 'nodes' and parts[3] == 'output':
            ref_id = parts[2]
            ref_field = parts[4]
            if ref_id not in id_to_meta:
                return {}, f"$ref to unknown node {ref_id}"
            out_schema = id_to_meta[ref_id].get('outputSchema') or {}
            props = (out_schema.get('properties') or {})
            addl = out_schema.get('additionalProperties', True)
            if ref_field in props:
                return props[ref_field], ''
            if addl:
                # additionalProperties true: accept any
                return {}, ''
            return {}, f"$ref field not in outputSchema: {ref}"
        return {}, f"unsupported $ref: {ref}"

    def walk_with_schema(obj: Any, schema: Dict[str, Any], node_id: str, path: str) -> List[str]:
        errs: List[str] = []
        if isinstance(obj, dict):
            if set(obj.keys()) == {'$ref'} and isinstance(obj['$ref'], str):
                ref_schema, err = resolve_ref_schema(obj['$ref'])
                if err:
                    errs.append(f"node {node_id}: {err}")
                else:
                    # If schema at this position is defined, ensure producer schema structurally satisfies it
                    if isinstance(schema, dict) and schema.get('type') is not None:
                        if not structural_subtype_satisfied(ref_schema or {}, schema):
                            errs.append(f"node {node_id}: $ref at {path} not structurally compatible with expected schema")
                return errs
            # Recurse into object properties using schema.properties when available
            props = (schema.get('properties') or {}) if isinstance(schema, dict) else {}
            for k, v in obj.items():
                sub_schema = props.get(k, {}) if isinstance(props, dict) else {}
                errs.extend(walk_with_schema(v, sub_schema, node_id, f"{path}.{k}"))
        elif isinstance(obj, list):
            items_schema = schema.get('items') if isinstance(schema, dict) else {}
            for idx, v in enumerate(obj):
                errs.extend(walk_with_schema(v, items_schema or {}, node_id, f"{path}[{idx}]"))
        return errs

    ref_errs: List[str] = []
    for n in nodes:
        expected_in = id_to_meta[n['id']].get('inputSchema', {'type': 'object'}) if n['id'] in id_to_meta else {'type': 'object'}
        ref_errs.extend(walk_with_schema(n.get('input'), expected_in, n.get('id'), '$.input'))
    if ref_errs:
        print('COMPILE_ERROR: ref compatibility errors:')
        for e in ref_errs:
            print('-', e)
        sys.exit(7)

    print('OK')

if __name__ == '__main__':
    main()
