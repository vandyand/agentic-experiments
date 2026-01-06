#!/usr/bin/env python3
import os
from typing import Any, Dict, Tuple


def _strictness() -> str:
    # explore | verify | prod
    mode = os.environ.get("AUTOMATOR_MODE", "explore").strip()
    return mode if mode in ("explore", "verify", "prod") else "explore"


def vet_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and tighten a JSON Schema object.

    - Enforce object schemas to carry required keys matching properties
    - Recursively set additionalProperties depending on strictness
    - Leaves non-object schemas unchanged
    """
    mode = _strictness()
    default_ap = False if mode in ("verify", "prod") else True

    def process(node: Any) -> Any:
        if not isinstance(node, dict):
            return node
        t = node.get("type")
        if t == "object" or (t is None and ("properties" in node or "required" in node)):
            props = node.get("properties") or {}
            if not isinstance(props, dict):
                props = {}
            # compute required := union(existing, keys(properties))
            req = node.get("required") or []
            if not isinstance(req, list):
                req = []
            req = sorted(set([x for x in req if isinstance(x, str)] + list(props.keys())))
            ap = node.get("additionalProperties")
            if ap is None:
                ap = default_ap
            out: Dict[str, Any] = {
                "type": "object",
                "properties": {},
                "required": req,
                "additionalProperties": ap,
            }
            # recurse into properties
            for k, v in props.items():
                out["properties"][k] = process(v)
            # recurse items if present
            if "items" in node:
                out["items"] = process(node["items"])  # type: ignore[index]
            # title/description passthrough
            for meta_key in ("title", "description", "$id"):
                if meta_key in node:
                    out[meta_key] = node[meta_key]
            # If closed and empty, add simple text property to avoid unusable schema
            if out.get("additionalProperties") is False and not out.get("properties"):
                out["properties"] = {"text": {"type": "string"}}
                out["required"] = ["text"]
            return out
        elif t == "array":
            out_arr: Dict[str, Any] = {"type": "array"}
            if "items" in node:
                out_arr["items"] = process(node["items"])  # type: ignore[index]
            return out_arr
        else:
            # primitive schema or unsupported; return as-is
            return dict(node)

    if not isinstance(schema, dict):
        return {"type": "object", "additionalProperties": not (_strictness() in ("verify", "prod"))}
    return process(schema)


def hydrate_sample(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Produce a deterministic sample instance that satisfies a simple object schema."""
    def sample_for(node: Any) -> Any:
        if not isinstance(node, dict):
            return None
        t = node.get("type")
        if t == "string":
            return node.get("default", "example")
        if t == "integer":
            return int(node.get("minimum", 0))
        if t == "number":
            return float(node.get("minimum", 0.0))
        if t == "boolean":
            return True
        if t == "array":
            item = node.get("items")
            return [] if item is None else [sample_for(item)]
        if t == "object" or (t is None and ("properties" in node or "required" in node)):
            props = node.get("properties") or {}
            req = node.get("required") or []
            out: Dict[str, Any] = {}
            if isinstance(props, dict):
                for k in props.keys():
                    out[k] = sample_for(props[k])
            if isinstance(req, list):
                for k in req:
                    if k not in out:
                        out[k] = "example"
            return out
        return None

    root = vet_schema(schema)
    inst = sample_for(root)
    return inst if isinstance(inst, dict) else {}


def validate_instance(schema: Dict[str, Any], instance: Dict[str, Any]) -> Tuple[bool, str]:
    """Lightweight validator for object/primitive types without jsonschema dependency."""
    try:
        def check(node: Any, inst: Any) -> bool:
            if not isinstance(node, dict):
                return True
            t = node.get("type")
            if t == "object" or (t is None and ("properties" in node or "required" in node)):
                if not isinstance(inst, dict):
                    return False
                props = node.get("properties") or {}
                req = node.get("required") or []
                if isinstance(req, list):
                    for k in req:
                        if k not in inst:
                            return False
                if isinstance(props, dict):
                    for k, sub in props.items():
                        if k in inst and not check(sub, inst[k]):
                            return False
                return True
            if t == "array":
                if not isinstance(inst, list):
                    return False
                item = node.get("items")
                if item is None:
                    return True
                return all(check(item, el) for el in inst)
            if t == "string":
                return isinstance(inst, str)
            if t == "integer":
                return isinstance(inst, int)
            if t == "number":
                return isinstance(inst, (int, float))
            if t == "boolean":
                return isinstance(inst, bool)
            return True

        ok = check(vet_schema(schema), instance)
        return (ok, "")
    except Exception as e:
        return (False, str(e))


if __name__ == "__main__":
    # Simple manual test
    s = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
    vs = vet_schema(s)
    ex = hydrate_sample(vs)
    ok, _ = validate_instance(vs, ex)
    print({"ok": ok, "example": ex})
