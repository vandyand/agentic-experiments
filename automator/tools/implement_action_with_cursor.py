#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")


def run_cmd(cmd: list, timeout: int = 900) -> Tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def generate_test_workflow(plugin: str, action: str, version: str, input_example: Dict[str, Any], out_path: Path, output_field: str | None) -> Path:
    ir = {
        "kind": "process",
        "version": "1",
        "metadata": {
            "name": f"test_{plugin.replace('.', '_')}_{action}",
            "createdAt": "2025-01-01T00:00:00Z",
            "risk": "low",
            "principal": {"id": "system:implement", "permissions": ["write:fs"]},
            "termination": {"maxNodes": 3, "maxRuntimeMs": 10000, "warnAtPct": 80},
        },
        "nodes": [
            {
                "id": "call",
                "actionRef": f"{plugin}.{action}",
                "schemaVersion": version,
                "input": input_example,
            },
            {
                "id": "write",
                "actionRef": "plugin.files.write",
                "schemaVersion": "v1",
                "dependsOn": ["call"],
                "input": {
                    "path": str(out_path),
                    "content": (
                        {"$ref": f"$.nodes.call.output.{output_field}"} if output_field else ""
                    ),
                    "overwrite": True,
                },
            },
        ],
    }
    try:
        import yaml  # type: ignore
        Path(ROOT, "runs").mkdir(parents=True, exist_ok=True)
        wf_path = Path(ROOT) / "runs" / f"test_{plugin.replace('.', '_')}_{action}.yaml"
        wf_path.write_text(yaml.safe_dump(ir, sort_keys=False), encoding="utf-8")
        return wf_path
    except Exception:
        wf_path = Path(ROOT) / "runs" / f"test_{plugin.replace('.', '_')}_{action}.json"
        wf_path.write_text(json.dumps(ir, indent=2), encoding="utf-8")
        return wf_path


def main() -> None:
    ap = argparse.ArgumentParser(description="Implement a new action handler using cursor-agent in headless mode")
    ap.add_argument("plugin")
    ap.add_argument("action")
    ap.add_argument("--version", default="v1")
    ap.add_argument("--model", default="openrouter/meta-llama/llama-3.3-70b-instruct:free")
    ap.add_argument("--schema-json", required=True)
    args = ap.parse_args()

    schemas = json.loads(args.schema_json)
    input_schema = schemas.get("inputSchema") or {"type": "object"}
    output_schema = schemas.get("outputSchema") or {"type": "object"}

    # Ensure registry exists; if not, scaffold minimal registry
    reg_name = f"{args.plugin}.{args.action}.{args.version}.json"
    reg_path = Path(ROOT) / "registry" / reg_name
    if not reg_path.exists():
        reg_doc = {
            "kind": "plugin",
            "name": args.plugin,
            "versions": {args.action: {args.version: {
                "title": f"Auto {args.plugin}.{args.action}",
                "requiredPermissions": [],
                "inputSchema": input_schema,
                "outputSchema": output_schema,
                "drift": {"strictMode": False}
            }}}
        }
        reg_path.write_text(json.dumps(reg_doc, indent=2), encoding="utf-8")

    handler_name = f"{args.plugin.replace('.', '_')}_{args.action}_{args.version}.py"
    handler_path = Path(ROOT) / "actions" / handler_name
    handler_path.parent.mkdir(parents=True, exist_ok=True)

    instruction = f"""
You are implementing a Python action handler for {args.plugin}.{args.action} ({args.version}).
- Edit exactly this file: {handler_path}
- Do not modify other files.
- Expose ACTIONS = {{ "{args.plugin}.{args.action}": handler }} where handler(node: dict, resolved_input: dict) -> dict
- The return must satisfy the outputSchema in {reg_path}.
- No external dependencies; standard library only.
- Deterministic; raise exceptions for invalid inputs.
- Provide the complete final file content for {handler_path}.

Input schema:
{json.dumps(input_schema, indent=2)}

Output schema:
{json.dumps(output_schema, indent=2)}
""".strip()

    # Call cursor-agent in non-interactive mode with full tools access
    cmd = [
        "cursor-agent", "--print", "--approve-mcps", "--output-format", "text", "agent", instruction
    ]
    rc, out, err = run_cmd(cmd, timeout=1800)
    # Regardless of output, proceed to validate & dry-run a test workflow

    # Create minimal input example
    input_example: Dict[str, Any] = {}
    if isinstance(input_schema, dict) and isinstance(input_schema.get("properties"), dict):
        for k, v in input_schema["properties"].items():
            t = v.get("type")
            if t == "string":
                input_example[k] = "example"
            elif t == "integer":
                input_example[k] = 1
            elif t == "number":
                input_example[k] = 1.0
            elif t == "boolean":
                input_example[k] = False
            elif t == "array":
                input_example[k] = []
            elif t == "object":
                input_example[k] = {}
    artifact = Path(ROOT) / "runs" / f"implement_{args.action}.out.json"
    # choose likely output field
    output_field = None
    if isinstance(output_schema, dict):
        req = output_schema.get("required")
        props = output_schema.get("properties")
        if isinstance(req, list) and req:
            output_field = req[0]
        elif isinstance(props, dict) and props:
            output_field = next(iter(props.keys()))
    wf_path = generate_test_workflow(args.plugin, args.action, args.version, input_example, artifact, output_field)

    vrc, vout, verr = run_cmd([AUTOMATOR, "validate", str(wf_path)])
    if vrc != 0:
        print("CURSOR_IMPLEMENT_VALIDATE_FAIL\n" + vout + verr)
        raise SystemExit(2)
    drc, dout, derr = run_cmd([AUTOMATOR, "dry-run", str(wf_path)])
    if drc != 0:
        print("CURSOR_IMPLEMENT_DRYRUN_FAIL\n" + dout + derr)
        raise SystemExit(3)

    print("CURSOR_IMPLEMENT_SUCCESS")


if __name__ == "__main__":
    main()
