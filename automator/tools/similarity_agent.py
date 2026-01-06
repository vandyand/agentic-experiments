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

from automator.tools.schema_agent import llm_complete  # type: ignore

SYSTEM = (
    "You are a JSON-only similarity scorer. Output STRICT JSON only.\n"
    "Given two items A and B, return {score: number in [0,1], rationale: string}.\n"
    "Score reflects semantic similarity; 1.0 means near-duplicate, 0.0 means unrelated."
)

PROMPT = (
    "{system}\n\nA:\n{a}\n\nB:\n{b}\n\nAnswer with JSON only."
)


def main() -> None:
    ap = argparse.ArgumentParser(description='Similarity agent: score similarity between two JSON items')
    ap.add_argument('--a', required=True, help='Path to JSON file A')
    ap.add_argument('--b', required=True, help='Path to JSON file B')
    ap.add_argument('--model', default=os.environ.get('SIMILARITY_MODEL', 'openrouter/meta-llama/llama-3.3-70b-instruct:free'))
    args = ap.parse_args()

    a = json.loads(Path(args.a).read_text(encoding='utf-8'))
    b = json.loads(Path(args.b).read_text(encoding='utf-8'))
    out = llm_complete(args.model, PROMPT.format(system=SYSTEM, a=json.dumps(a), b=json.dumps(b)), timeout=120)
    try:
        start = out.find('{'); end = out.rfind('}')
        data: Dict[str, Any] = json.loads(out[start:end+1]) if start >= 0 and end > start else {}
    except Exception:
        data = {"score": 0.0, "rationale": "parse_error"}
    print(json.dumps(data))


if __name__ == '__main__':
    main()
