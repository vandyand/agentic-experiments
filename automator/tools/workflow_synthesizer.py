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
AUTOMATOR = os.path.join(ROOT, 'automator')
EXAMPLES_DIR = os.path.join(ROOT, 'examples')


def run_cmd(cmd: list, timeout: int = 600) -> tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ''), (p.stderr or '')


def synthesize_ir_from_goal(goal: str) -> Dict[str, Any]:
    """Minimal heuristic IR composer using common actions.
    If goal mentions 'wiki' or 'summary', compose http.get -> jq -> llm -> write.
    Otherwise use echo-write template from planner.
    """
    from automator.planner import generate_echo_write_ir, iso_now
    import re
    g = goal.lower()
    if any(k in g for k in ["wiki", "wikipedia", "summary", "summarize"]):
        # A small pattern using allowed actions
        return {
            "kind": "process",
            "version": "1",
            "metadata": {
                "name": "auto_wiki_summary",
                "createdAt": iso_now(),
                "risk": "low",
                "principal": {"id": "system:synth", "permissions": ["read:http", "execute:llm", "write:fs"]},
                "termination": {"maxNodes": 15, "maxRuntimeMs": 120000, "warnAtPct": 80},
            },
            "nodes": [
                {"id": "set_query", "actionRef": "plugin.core.echo", "schemaVersion": "v1", "input": {"message": goal}},
                {"id": "search", "actionRef": "plugin.http.get", "schemaVersion": "v1", "dependsOn": ["set_query"],
                 "input": {"url": "https://en.wikipedia.org/w/api.php", "params": {"action": "query", "list": "search", "srsearch": {"$ref": "$.nodes.set_query.output.message"}, "format": "json"}, "headers": {"User-Agent": "automator"}}},
                {"id": "titles", "actionRef": "plugin.transform.jq", "schemaVersion": "v1", "dependsOn": ["search"],
                 "input": {"data": {"$ref": "$.nodes.search.output.json.query.search"}, "expression": ".[0:3] | map(.title)"}},
                {"id": "fetch1", "actionRef": "plugin.http.get", "schemaVersion": "v1", "dependsOn": ["titles"],
                 "input": {"url": "https://en.wikipedia.org/w/api.php", "params": {"action": "query", "prop": "extracts", "explaintext": 1, "exintro": 1, "titles": {"$ref": "$.nodes.titles.output.result[0]"}, "format": "json"}, "headers": {"User-Agent": "automator"}}},
                {"id": "content", "actionRef": "plugin.transform.jq", "schemaVersion": "v1", "dependsOn": ["fetch1"],
                 "input": {"data": {"$ref": "$.nodes.fetch1.output.json"}, "expression": ".query.pages | to_entries | map(.value.extract) | .[0]"}},
                {"id": "summarize", "actionRef": "plugin.llm.complete", "schemaVersion": "v1", "dependsOn": ["content"],
                 "input": {"model": "openrouter/meta-llama/llama-3.3-70b-instruct:free", "prompt": "Summarize this:\n{ $ref: \"$.nodes.content.output.result\" }"}},
                {"id": "write", "actionRef": "plugin.files.write", "schemaVersion": "v1", "dependsOn": ["summarize"],
                 "input": {"path": str(Path(EXAMPLES_DIR) / "auto_summary.md"), "content": {"$ref": "$.nodes.summarize.output.text"}, "overwrite": True}},
            ],
        }
    # Fallback simple echo-write
    return generate_echo_write_ir(goal, str(Path(EXAMPLES_DIR) / "planner_output.txt"))


def main() -> None:
    ap = argparse.ArgumentParser(description='Synthesize a workflow IR from a goal and validate/dry-run it')
    ap.add_argument('--goal', required=True)
    ap.add_argument('--out', default=str(Path(ROOT) / 'runs' / 'synth.yaml'))
    args = ap.parse_args()

    ir = synthesize_ir_from_goal(args.goal)
    # Write IR
    try:
        import yaml  # type: ignore
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(yaml.safe_dump(ir, sort_keys=False), encoding='utf-8')
    except Exception:
        Path(args.out).write_text(json.dumps(ir, indent=2), encoding='utf-8')

    # Validate and dry-run
    vrc, vout, verr = run_cmd([AUTOMATOR, 'validate', args.out])
    drc, dout, derr = run_cmd([AUTOMATOR, 'dry-run', args.out])
    print(json.dumps({
        'validate': 'OK' if vrc == 0 else 'FAIL',
        'dry_run': 'OK' if drc == 0 else 'FAIL',
        'ir_path': args.out,
    }))
    raise SystemExit(0 if (vrc == 0 and drc == 0) else 3)


if __name__ == '__main__':
    main()
