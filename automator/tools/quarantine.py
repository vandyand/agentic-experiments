#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(__file__))
QUAR_DIR = os.path.join(ROOT, 'quarantine')
QUAR_FILE = os.path.join(QUAR_DIR, 'actions.jsonl')


def add(action_ref: str, version: str, reason: str) -> None:
    Path(QUAR_DIR).mkdir(parents=True, exist_ok=True)
    with open(QUAR_FILE, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'actionRef': action_ref, 'version': version, 'reason': reason}) + '\n')


def list_all():
    items = []
    try:
        with open(QUAR_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    items.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        pass
    return items


def main() -> None:
    ap = argparse.ArgumentParser(description='Manage quarantine list for actions')
    sub = ap.add_subparsers(dest='cmd')
    ap_add = sub.add_parser('add')
    ap_add.add_argument('--actionRef', required=True)
    ap_add.add_argument('--version', default='v1')
    ap_add.add_argument('--reason', default='flaky')
    sub.add_parser('list')
    args = ap.parse_args()

    if args.cmd == 'add':
        add(args.actionRef, args.version, args.reason)
        print(json.dumps({'ok': True}))
    else:
        print(json.dumps({'ok': True, 'items': list_all()}))


if __name__ == '__main__':
    main()
