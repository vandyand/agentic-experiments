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

# Reuse aider-based LLM caller
from automator.tools.schema_agent import llm_complete  # type: ignore

SYSTEM = (
    "You are a rigorous reviewer. Output STRICT JSON only.\n"
    "Task: Review and, if needed, FIX a recommender's proposals so AT LEAST ONE of actions or workflows is present,\n"
    "deduped, novel vs history, and not present in registry/backlog.\n"
    "Enforce fields: actions must include {plugin, action, version, rationale, testability, acceptanceCriteria},\n"
    "workflows must include {name, goal, rationale, testability, acceptanceCriteria}.\n"
    "Remove or fix items missing required fields. Keep lists small (<=5)."
)


def build_prompt(inputs: Dict[str, Any]) -> str:
    return (
        f"{SYSTEM}\n\n"
        f"CURRENT_PROPOSALS:\n{json.dumps(inputs.get('proposals') or {}, indent=2)}\n\n"
        f"THEME:\n{json.dumps((inputs.get('proposals') or {}).get('theme') or '')}\n\n"
        f"REGISTRY:\n{json.dumps(inputs.get('registry') or [], indent=2)}\n\n"
        f"BACKLOG_ACTIONS:\n{json.dumps(inputs.get('backlog_actions') or [], indent=2)}\n\n"
        f"BACKLOG_WORKFLOWS:\n{json.dumps(inputs.get('backlog_workflows') or [], indent=2)}\n\n"
        f"HISTORY_NAMES:\n{json.dumps(inputs.get('history') or [], indent=2)}\n\n"
        f"Constraints: Keep JSON minimal; version defaults to 'v1' when omitted; avoid repeats.\n"
        f"Output ONLY JSON. Start with '{{' and end with '}}'.\n"
        f"Examples (format only):\n"
        f"{{\"actions\":[{{\"plugin\":\"plugin.transform\",\"action\":\"csv_to_json\",\"version\":\"v1\",\"rationale\":\"Convert CSV\",\"testability\":\"Provide CSV input\",\"acceptanceCriteria\":[\"Schema valid\"]}}],\n"
        f" \"workflows\":[{{\"name\":\"csv_pipeline\",\"goal\":\"Ingest CSV and write file\",\"rationale\":\"Basic ingestion\",\"testability\":\"Dry-run produces content\",\"acceptanceCriteria\":[\"Write succeeds\"]}}]}}"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description='Reviewer agent that fixes recommender outputs')
    ap.add_argument('--input-json', required=True, help='Path to JSON file with proposals and context')
    ap.add_argument('--model', default=os.environ.get('REVIEWER_MODEL', 'openrouter/meta-llama/llama-3.3-70b-instruct:free'))
    args = ap.parse_args()

    data = json.loads(Path(args.input_json).read_text(encoding='utf-8'))
    out = llm_complete(args.model, build_prompt(data), timeout=180)
    try:
        start = out.find('{')
        end = out.rfind('}')
        fixed = json.loads(out[start:end+1]) if start >= 0 and end > start else {}
    except Exception:
        fixed = {}
    print(json.dumps(fixed))


if __name__ == '__main__':
    main()
