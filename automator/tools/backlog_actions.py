#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(__file__))
BACKLOG_DIR = os.path.join(ROOT, "backlog")
BACKLOG_FILE = os.path.join(BACKLOG_DIR, "actions.jsonl")
AUTOMATOR = os.path.join(ROOT, "automator")


def ensure_backlog() -> None:
    os.makedirs(BACKLOG_DIR, exist_ok=True)
    Path(BACKLOG_FILE).touch(exist_ok=True)


def load_backlog() -> List[Dict[str, Any]]:
    ensure_backlog()
    items: List[Dict[str, Any]] = []
    with open(BACKLOG_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except Exception:
                continue
    return items


def append_item(item: Dict[str, Any]) -> None:
    ensure_backlog()
    with open(BACKLOG_FILE, 'a', encoding='utf-8') as f:
        f.write(json.dumps(item) + "\n")


def update_status(item_id: int, status: str) -> None:
    items = load_backlog()
    for it in items:
        if it.get('id') == item_id:
            it['status'] = status
    tmp = BACKLOG_FILE + ".tmp"
    with open(tmp, 'w', encoding='utf-8') as f:
        for it in items:
            f.write(json.dumps(it) + "\n")
    os.replace(tmp, BACKLOG_FILE)


def cmd_list(args: argparse.Namespace) -> None:
    items = load_backlog()
    if args.status:
        items = [i for i in items if i.get('status') == args.status]
    for it in items:
        print(json.dumps(it))


def run_cmd(cmd: List[str]) -> tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def cmd_implement_all(args: argparse.Namespace) -> None:
    items = load_backlog()
    queued = [i for i in items if i.get('status') == 'queued']
    for it in queued:
        item_id = it['id']
        plugin = it['plugin']
        action = it['action']
        version = it.get('version') or 'v1'
        # Skip if already present in registry
        registry_path = os.path.join(ROOT, 'registry', f"{plugin}.{action}.{version}.json")
        if os.path.exists(registry_path):
            update_status(item_id, 'done')
            print(f"Skipped {plugin}.{action}:{version} (already exists)")
            continue
        input_schema = json.dumps(it.get('inputSchema') or {"type": "object", "additionalProperties": True})
        output_schema = json.dumps(it.get('outputSchema') or {"type": "object", "additionalProperties": True})
        update_status(item_id, 'in_progress')
        rc, out, err = run_cmd([AUTOMATOR, 'new-action', plugin, action, '--version', version, '--input-schema', input_schema, '--output-schema', output_schema])
        if rc == 0:
            # Try validate/dry-run any example that might reference it later; for now, mark as done
            update_status(item_id, 'done')
            print(f"Implemented {plugin}.{action}:{version}")
        else:
            update_status(item_id, 'failed')
            print(f"FAILED to implement {plugin}.{action}:{version}\n{out}{err}")


def cmd_add(args: argparse.Namespace) -> None:
    from time import time, gmtime, strftime
    item = {
        'id': int(time() * 1000),
        'plugin': args.plugin,
        'action': args.action,
        'version': args.version,
        'title': args.title or f"Proposed action {args.plugin}.{args.action}",
        'rationale': args.rationale or '',
        'status': 'queued',
        'proposedBy': args.proposed_by or 'user',
        'createdAt': strftime('%Y-%m-%dT%H:%M:%SZ', gmtime()),
        'inputSchema': json.loads(args.input_schema) if args.input_schema else {"type": "object", "additionalProperties": True},
        'outputSchema': json.loads(args.output_schema) if args.output_schema else {"type": "object", "additionalProperties": True},
    }
    append_item(item)
    print(json.dumps(item))


def main() -> None:
    ap = argparse.ArgumentParser(description='Manage the new action backlog')
    sub = ap.add_subparsers(dest='sub')

    sp_list = sub.add_parser('list', help='List backlog items')
    sp_list.add_argument('--status', choices=['queued','in_progress','done','failed'])
    sp_list.set_defaults(func=cmd_list)

    sp_impl = sub.add_parser('implement-all', help='Implement all queued actions')
    sp_impl.set_defaults(func=cmd_implement_all)

    sp_add = sub.add_parser('add', help='Add a new proposed action')
    sp_add.add_argument('plugin')
    sp_add.add_argument('action')
    sp_add.add_argument('--version', default='v1')
    sp_add.add_argument('--title')
    sp_add.add_argument('--rationale')
    sp_add.add_argument('--proposed-by')
    sp_add.add_argument('--input-schema')
    sp_add.add_argument('--output-schema')
    sp_add.set_defaults(func=cmd_add)

    args = ap.parse_args()
    if not hasattr(args, 'func'):
        ap.print_help()
        raise SystemExit(1)
    args.func(args)


if __name__ == '__main__':
    main()
