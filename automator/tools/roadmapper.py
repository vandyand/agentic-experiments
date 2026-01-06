#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
EXAMPLES_DIR = os.path.join(ROOT, "examples")
RUNS_DIR = os.path.join(ROOT, "runs")
REGISTRY_DIR = os.path.join(ROOT, "registry")
BACKLOG_DIR = os.path.join(ROOT, "backlog")
BACKLOG_ACTIONS = os.path.join(BACKLOG_DIR, "actions.jsonl")
BACKLOG_WORKFLOWS = os.path.join(BACKLOG_DIR, "workflows.jsonl")


def ensure_backlog() -> None:
    os.makedirs(BACKLOG_DIR, exist_ok=True)
    Path(BACKLOG_ACTIONS).touch(exist_ok=True)
    Path(BACKLOG_WORKFLOWS).touch(exist_ok=True)


def load_examples() -> List[Path]:
    p = Path(EXAMPLES_DIR)
    if not p.exists():
        return []
    files: List[Path] = []
    for ext in ("*.yaml", "*.yml", "*.json"):
        files.extend(sorted(p.glob(ext)))
    return files


def load_registry() -> List[Tuple[str, str, str]]:
    trips: List[Tuple[str, str, str]] = []
    for name in os.listdir(REGISTRY_DIR):
        if not name.endswith('.json'):
            continue
        try:
            doc = json.loads(Path(REGISTRY_DIR, name).read_text(encoding='utf-8'))
            plugin = doc.get('name')
            versions = doc.get('versions') or {}
            for action, ver_map in versions.items():
                for ver in ver_map.keys():
                    trips.append((str(plugin), str(action), str(ver)))
        except Exception:
            continue
    return trips


def scan_refine_unknown_actions() -> List[Tuple[str, str, str]]:
    # Parse unknown_actions.txt breadcrumbs from refine runs
    candidates: List[Tuple[str, str, str]] = []
    runs = Path(RUNS_DIR)
    if not runs.exists():
        return candidates
    for r in sorted(runs.glob("refine_*/iter_*/unknown_actions.txt")):
        try:
            lines = [ln.strip() for ln in r.read_text(encoding='utf-8').splitlines() if ln.strip()]
            for ln in lines:
                # format like: plugin.transform.slugify (schemaVersion=v1)
                if "(" in ln:
                    ar, rest = ln.split("(", 1)
                    ar = ar.strip()
                    parts = ar.split('.')
                    if len(parts) >= 3:
                        plugin = '.'.join(parts[:2])
                        action = parts[2]
                        ver = 'v1'
                        if 'schemaVersion=' in rest:
                            ver = rest.split('schemaVersion=')[-1].split(')')[0]
                        candidates.append((plugin, action, ver))
        except Exception:
            continue
    return candidates


def propose_actions(top_n: int = 5) -> List[Dict[str, Any]]:
    seen = set(load_registry())
    unknown = scan_refine_unknown_actions()
    proposals: List[Dict[str, Any]] = []
    # Score by frequency in unknown listings
    freq: Dict[Tuple[str, str, str], int] = {}
    for trip in unknown:
        if trip in seen:
            continue
        freq[trip] = freq.get(trip, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:top_n]
    for (plugin, action, ver), score in ranked:
        proposals.append({
            'plugin': plugin,
            'action': action,
            'version': ver,
            'score': score,
            'rationale': f"Encountered during refine runs {score}x; fills coverage gap",
        })
    return proposals


def append_actions(items: List[Dict[str, Any]]) -> None:
    ensure_backlog()
    from time import time, gmtime, strftime
    with open(BACKLOG_ACTIONS, 'a', encoding='utf-8') as f:
        for it in items:
            entry = {
                'id': int(time() * 1000),
                'plugin': it['plugin'],
                'action': it['action'],
                'version': it.get('version') or 'v1',
                'title': f"Proposed action {it['plugin']}.{it['action']}",
                'rationale': it.get('rationale') or '',
                'status': 'queued',
                'proposedBy': 'roadmapper',
                'createdAt': strftime('%Y-%m-%dT%H:%M:%SZ', gmtime()),
                'inputSchema': {"type": "object", "additionalProperties": True},
                'outputSchema': {"type": "object", "additionalProperties": True},
            }
            f.write(json.dumps(entry) + "\n")


def propose_workflows(top_n: int = 3) -> List[Dict[str, Any]]:
    # Heuristic seeds from example patterns
    seeds = [
        {"name": "http_to_file", "pattern": ["plugin.http.get", "plugin.files.write"], "score": 2},
        {"name": "http_jq_llm_summary", "pattern": ["plugin.http.get", "plugin.transform.jq", "plugin.llm.complete", "plugin.files.write"], "score": 3},
    ]
    return seeds[:top_n]


def append_workflows(items: List[Dict[str, Any]]) -> None:
    ensure_backlog()
    from time import time, gmtime, strftime
    with open(BACKLOG_WORKFLOWS, 'a', encoding='utf-8') as f:
        for it in items:
            entry = {
                'id': int(time() * 1000),
                'name': it.get('name') or 'workflow',
                'pattern': it.get('pattern') or [],
                'score': it.get('score') or 0,
                'status': 'queued',
                'proposedBy': 'roadmapper',
                'createdAt': strftime('%Y-%m-%dT%H:%M:%SZ', gmtime()),
            }
            f.write(json.dumps(entry) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser(description='Propose next actions/workflows and enqueue to backlog')
    ap.add_argument('--top-actions', type=int, default=5)
    ap.add_argument('--top-workflows', type=int, default=3)
    args = ap.parse_args()

    actions = propose_actions(args.top_actions)
    if actions:
        append_actions(actions)
        print(json.dumps({"enqueued_actions": len(actions)}))
    wfs = propose_workflows(args.top_workflows)
    if wfs:
        append_workflows(wfs)
        print(json.dumps({"enqueued_workflows": len(wfs)}))


if __name__ == '__main__':
    main()
