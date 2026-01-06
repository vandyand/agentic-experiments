#!/usr/bin/env python3
import os, json, sys
ROOT = os.path.dirname(os.path.dirname(__file__))
RUNS = os.path.join(ROOT, 'runs')

if not os.path.isdir(RUNS):
    print('No runs directory found')
    sys.exit(1)

latest = None
for d in sorted(os.listdir(RUNS), reverse=True):
    if os.path.exists(os.path.join(RUNS, d, 'events.jsonl')):
        latest = d
        break
if latest is None:
    print('No runs with events found')
    sys.exit(1)
path = os.path.join(RUNS, latest, 'events.jsonl')
print(f"=== Workflow: {latest} ===")

events = []
with open(path, 'r') as f:
    for line in f:
        try:
            events.append(json.loads(line))
        except Exception:
            pass

nodes = [e for e in events if e.get('type') == 'node_succeeded']
print('Node Performance:')
for e in sorted(nodes, key=lambda x: x.get('duration_ms', 0), reverse=True):
    dur_s = (e.get('duration_ms', 0) / 1000.0)
    out_kb = (e.get('output_size_bytes', 0) / 1024.0)
    print(f"  {e.get('nodeId')}: {dur_s:.2f}s ({out_kb:.1f}KB output)")

retries = [e for e in events if e.get('type') == 'node_retry_scheduled']
print(f"\nRetries: {'No retries' if not retries else len(retries)}")

summary = next((e for e in events if e.get('type') == 'workflow_completed'), None)
print('\nSummary:')
print(json.dumps(summary or {}, indent=2))
