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

PROMPT = (
    "You are a JSON-only agent. Output STRICT JSON ONLY. Start with '{' and end with '}'.\n"
    "Return an object with keys: inputSchema (object), outputSchema (object).\n"
    "Example minimal valid response: {\"inputSchema\": {\"type\": \"object\"}, \"outputSchema\": {\"type\": \"object\"}}\n"
)


def main() -> None:
    ap = argparse.ArgumentParser(description='Run repeated JSON-only LLM calls to test reliability')
    ap.add_argument('--model', default=os.environ.get('OPENROUTER_MODEL', 'openrouter/meta-llama/llama-3.3-70b-instruct:free'))
    ap.add_argument('--runs', type=int, default=5)
    args = ap.parse_args()

    ok = 0
    for i in range(args.runs):
        out = llm_complete(args.model, PROMPT, timeout=120)
        start = out.find('{'); end = out.rfind('}')
        try:
            data: Dict[str, Any] = json.loads(out[start:end+1]) if start >= 0 and end > start else {}
            if isinstance(data.get('inputSchema'), dict) and isinstance(data.get('outputSchema'), dict):
                ok += 1
        except Exception:
            pass
    print(json.dumps({'runs': args.runs, 'ok': ok, 'pass_rate': ok / max(1, args.runs)}))


if __name__ == '__main__':
    main()
