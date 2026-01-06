#!/usr/bin/env python3
import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Dict, Any, List

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")


def run_cmd(cmd: List[str]) -> tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def build_action_smoke_workflow() -> Dict[str, Any]:
    # Covers: http.get -> transform.xml2json -> files.write (xml,json) + http.post
    return {
        "kind": "process",
        "version": "1",
        "metadata": {
            "name": "selftest_actions",
            "createdAt": "2025-01-01T00:00:00Z",
            "risk": "low",
            "principal": {"id": "system:selftest", "permissions": ["read:http", "write:fs"]},
            "termination": {"maxNodes": 10, "maxRuntimeMs": 20000, "warnAtPct": 80},
        },
        "nodes": [
            {
                "id": "fetch_arxiv",
                "actionRef": "plugin.http.get",
                "schemaVersion": "v1",
                "input": {
                    "url": "https://export.arxiv.org/api/query",
                    "params": {"search_query": "all:transformer", "start": 0, "max_results": 5},
                    "headers": {"Accept": "application/atom+xml", "User-Agent": "automator-selftest"},
                },
                "timeoutMs": 8000,
            },
            {
                "id": "xml2json",
                "actionRef": "plugin.transform.xml2json",
                "schemaVersion": "v1",
                "dependsOn": ["fetch_arxiv"],
                "input": {"xml": {"$ref": "$.nodes.fetch_arxiv.output.body"}},
                "timeoutMs": 3000,
            },
            {
                "id": "write_xml",
                "actionRef": "plugin.files.write",
                "schemaVersion": "v1",
                "dependsOn": ["fetch_arxiv"],
                "input": {
                    "path": os.path.join(ROOT, "runs", "selftest_xml.json"),
                    "content": {"$ref": "$.nodes.fetch_arxiv.output.body"},
                    "overwrite": True,
                },
                "timeoutMs": 2000,
            },
            {
                "id": "write_json",
                "actionRef": "plugin.files.write",
                "schemaVersion": "v1",
                "dependsOn": ["xml2json"],
                "input": {
                    "path": os.path.join(ROOT, "runs", "selftest_json.json"),
                    "content": {"$ref": "$.nodes.xml2json.output.json"},
                    "overwrite": True,
                },
                "timeoutMs": 2000,
            },
            {
                "id": "post_test",
                "actionRef": "plugin.http.post",
                "schemaVersion": "v1",
                "input": {
                    "url": "https://httpbin.org/post",
                    "json": {"hello": "world"},
                    "headers": {"User-Agent": "automator-selftest"},
                },
                "timeoutMs": 5000,
            },
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Run automator action self-tests (validate + dry-run)")
    ap.add_argument("--write-workflow", help="Optional path to write generated workflow")
    args = ap.parse_args()

    wf = build_action_smoke_workflow()
    tmp_dir = Path(ROOT) / "runs"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    wf_path = Path(args.write_workflow or (tmp_dir / "selftest_actions.yaml"))

    # Write YAML
    try:
        import yaml  # type: ignore
        wf_path.write_text(yaml.safe_dump(wf, sort_keys=False), encoding="utf-8")
    except Exception:
        wf_path.write_text(json.dumps(wf, indent=2), encoding="utf-8")

    # Validate
    rc, out, err = run_cmd([AUTOMATOR, "validate", str(wf_path)])
    print("[selftest] validate rc=", rc)
    if rc != 0:
        print(out + err)
        raise SystemExit(2)

    # Dry-run
    rc, out, err = run_cmd([AUTOMATOR, "dry-run", str(wf_path)])
    print("[selftest] dry-run rc=", rc)
    if rc != 0:
        print(out + err)
        raise SystemExit(3)

    print("SELFTEST_OK")


if __name__ == "__main__":
    main()
