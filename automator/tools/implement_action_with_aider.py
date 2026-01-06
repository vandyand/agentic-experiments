#!/usr/bin/env python3
import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")
USE_SCHEMA_AUTOMATA = os.environ.get("AUTOMATOR_SCHEMA_AUTOMATA", "1") not in ("0", "false", "False")

try:
    from automator.tools import schema_automata_adapter as schema_adapt  # type: ignore
except Exception:
    schema_adapt = None  # type: ignore


def run_cmd(cmd: list, timeout: int = 600) -> Tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def aider_call(model: str, message_md: str, files: list, timeout: int = 900) -> Tuple[int, str, str]:
    import subprocess, tempfile
    env = os.environ.copy()
    if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
        env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
    env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(message_md)
        msg_path = f.name
    cmd = [
        "aider", "--no-pretty", "--no-stream", "--yes-always", "--no-git", "--edit-format", "whole",
        "--model", model, "--message-file", msg_path, *files
    ]
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, (p.stdout or ""), (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "", "aider timeout"


def generate_test_workflow(plugin: str, action: str, version: str, input_example: Dict[str, Any], out_path: Path, output_field: str | None) -> None:
    runs_dir = os.environ.get("AUTOMATOR_RUNS_DIR")
    base_runs = Path(runs_dir) if runs_dir else Path(ROOT) / "runs"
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
                        {"$ref": f"$.nodes.call.output.{output_field}"}
                        if output_field else ""
                    ),
                    "overwrite": True,
                },
            },
        ],
    }
    try:
        import yaml  # type: ignore
        base_runs.mkdir(parents=True, exist_ok=True)
        wf_path = base_runs / f"test_{plugin.replace('.', '_')}_{action}.yaml"
        wf_path.write_text(yaml.safe_dump(ir, sort_keys=False), encoding="utf-8")
        return
    except Exception:
        base_runs.mkdir(parents=True, exist_ok=True)
        wf_path = base_runs / f"test_{plugin.replace('.', '_')}_{action}.json"
        wf_path.write_text(json.dumps(ir, indent=2), encoding="utf-8")
        return


def main() -> None:
    ap = argparse.ArgumentParser(description="Implement a new action handler using Aider with robustness loop")
    ap.add_argument("plugin")
    ap.add_argument("action")
    ap.add_argument("--version", default="v1")
    ap.add_argument("--model", default="openrouter/meta-llama/llama-3.3-70b-instruct:free")
    ap.add_argument("--schema-json", help="JSON containing inputSchema and outputSchema")
    ap.add_argument("--max-iters", type=int, default=5)
    args = ap.parse_args()

    # Scaffold registry + handler
    schemas = json.loads(args.schema_json) if args.schema_json else {"inputSchema": {"type":"object"}, "outputSchema": {"type":"object"}}
    input_schema = schemas.get("inputSchema") or {"type":"object"}
    output_schema = schemas.get("outputSchema") or {"type":"object"}

    # Vet/normalize schemas using schema automata if enabled
    if USE_SCHEMA_AUTOMATA and schema_adapt is not None:
        input_schema = schema_adapt.vet_schema(input_schema)  # type: ignore[attr-defined]
        output_schema = schema_adapt.vet_schema(output_schema)  # type: ignore[attr-defined]
    else:
        # Fallback sanitizer
        def _sanitize(s: Dict[str, Any]) -> Dict[str, Any]:
            if not isinstance(s, dict):
                return {"type": "object", "additionalProperties": True}
            t = s.get("type") or "object"
            if t != "object":
                return {"type": "object", "additionalProperties": True}
            props = s.get("properties") or {}
            if not isinstance(props, dict):
                props = {}
            reqs = s.get("required") or []
            if isinstance(reqs, list):
                reqs = [r for r in reqs if r in props]
            out = {
                "type": "object",
                "properties": props,
                "required": reqs,
                "additionalProperties": True if s.get("additionalProperties") is None else s.get("additionalProperties"),
            }
            if out.get("additionalProperties") is False and not out.get("properties"):
                out["properties"] = {"text": {"type": "string"}}
                out["required"] = ["text"]
            return out
        input_schema = _sanitize(input_schema)
        output_schema = _sanitize(output_schema)

    rc, out, err = run_cmd([AUTOMATOR, "new-action", args.plugin, args.action, "--version", args.version, "--input-schema", json.dumps(input_schema), "--output-schema", json.dumps(output_schema)])
    if rc != 0:
        print("IMPLEMENT_SCAFFOLD_ERROR:\n" + out + err)
        raise SystemExit(2)

    # If schemas are empty/closed, relax with sensible defaults
    handler_name = f"{args.plugin.replace('.', '_')}_{args.action}_{args.version}.py"
    handler_path = os.path.join(ROOT, "actions", handler_name)
    registry_name = f"{args.plugin}.{args.action}.{args.version}.json"
    registry_path = os.path.join(ROOT, "registry", registry_name)
    try:
        reg = json.loads(Path(registry_path).read_text(encoding="utf-8"))
        meta = reg["versions"][args.action][args.version]
        ins = meta.get("inputSchema") or {}
        outs = meta.get("outputSchema") or {}
        changed = False
        if ins.get("additionalProperties") is False and not ins.get("properties"):
            ins.update({
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            })
            changed = True
        if outs.get("additionalProperties") is False and not outs.get("properties"):
            outs.update({
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            })
            changed = True
        if changed:
            meta["inputSchema"] = ins
            meta["outputSchema"] = outs
            Path(registry_path).write_text(json.dumps(reg, indent=2), encoding="utf-8")
            input_schema = ins
            output_schema = outs
    except Exception:
        pass

    instruction_base = f"""
You are implementing a new action for our automation engine.

1) Implement the Python handler file at: {handler_path}
   - Expose ACTIONS = {{ "{args.plugin}.{args.action}": handler }}
   - handler(node: dict, resolved_input: dict) -> dict
   - Return object MUST satisfy the outputSchema in: {registry_path}
   - Pure Python standard lib only. Deterministic. Raise on invalid input.

2) Make the test workflow valid at: runs/test_{args.plugin.replace('.', '_')}_{args.action}.yaml
   - Provide a minimal, valid input example for the new action so that dry-run passes
   - Ensure the write node references a concrete output field, e.g. $.nodes.call.output.<field>

Guidance:
- Prefer input field 'text' for text-like transforms when schema is permissive
- Prefer output field 'text' for transform results when schema is permissive
""".strip()

    # Robustness loop: implement -> validate minimal workflow -> dry-run minimal workflow
    runs_dir = os.environ.get("AUTOMATOR_RUNS_DIR")
    out_dir = Path(runs_dir) if runs_dir else (Path(ROOT) / "runs")
    out_dir.mkdir(exist_ok=True, parents=True)
    artifact = out_dir / f"implement_{args.action}.out.json"

    # Generate minimal input example (schema-driven)
    if USE_SCHEMA_AUTOMATA and schema_adapt is not None:
        input_example = schema_adapt.hydrate_sample(input_schema)  # type: ignore[attr-defined]
    else:
        input_example: Dict[str, Any] = {}
        if isinstance(input_schema, dict):
            props = input_schema.get("properties") or {}
            reqs = input_schema.get("required") or []
            if isinstance(props, dict):
                for k, v in props.items():
                    if k in ("url",):
                        input_example[k] = "https://example.com"
                    elif v.get("type") == "string":
                        input_example[k] = "example"
                    elif v.get("type") == "integer":
                        input_example[k] = 1
                    elif v.get("type") == "boolean":
                        input_example[k] = False
                    elif v.get("type") == "array":
                        input_example[k] = []
                    elif v.get("type") == "object":
                        input_example[k] = {}
            if isinstance(reqs, list):
                for rk in reqs:
                    if rk not in input_example:
                        input_example[rk] = "example"
    # Minimal workflow writes full output object; OK for tests
    # Choose a likely output field from output_schema
    output_field = None
    if isinstance(output_schema, dict):
        req = output_schema.get("required")
        props = output_schema.get("properties")
        if isinstance(req, list) and req:
            output_field = req[0]
        elif isinstance(props, dict) and props:
            output_field = next(iter(props.keys()))
    # Default fallback only if schema gives no guidance
    if not input_example:
        input_example = {"text": "example"}
    if not output_field:
        output_field = "text"
    generate_test_workflow(args.plugin, args.action, args.version, input_example, artifact, output_field)

    for i in range(1, args.max_iters + 1):
        # Build iteration-specific instruction carrying recent errors if any
        instruction = instruction_base
        rc, aout, aerr = aider_call(args.model, instruction, [handler_path, str((Path(ROOT)/"runs"/f"test_{args.plugin.replace('.', '_')}_{args.action}.yaml"))], timeout=900)
        if rc != 0:
            print(f"[iter {i}] aider FAILED\n" + (aout + aerr)[:500])
            continue
        # Validate + dry-run
        wf_guess_yaml = Path(ROOT) / "runs" / f"test_{args.plugin.replace('.', '_')}_{args.action}.yaml"
        wf_guess_json = Path(ROOT) / "runs" / f"test_{args.plugin.replace('.', '_')}_{args.action}.json"
        wf_path = wf_guess_yaml if wf_guess_yaml.exists() else wf_guess_json
        vrc, vout, verr = run_cmd([AUTOMATOR, "validate", str(wf_path)])
        if vrc != 0:
            print(f"[iter {i}] validate FAIL\n" + vout + verr)
            continue
        drc, dout, derr = run_cmd([AUTOMATOR, "dry-run", str(wf_path)])
        if drc == 0:
            print("IMPLEMENT_SUCCESS")
            print(str(wf_path))
            return
        else:
            print(f"[iter {i}] dry-run FAIL\n" + dout + derr)
            continue

    print("IMPLEMENT_FAILED: Max iterations reached")
    raise SystemExit(3)


if __name__ == "__main__":
    main()
