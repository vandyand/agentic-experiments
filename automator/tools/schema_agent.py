#!/usr/bin/env python3
import argparse
import json
import os
import sys
from typing import Any, Dict

# Robust LLM caller with multiple fallbacks (OpenRouter/OpenAI HTTP, aider CLI, ollama CLI)
def llm_complete(model: str, prompt: str, timeout: int = 60) -> str:
    import subprocess, tempfile, shutil
    env = os.environ.copy()
    # 1) OpenRouter/OpenAI HTTP (OpenAI-compatible)
    try:
        import requests  # type: ignore
        api_key = env.get("OPENROUTER_API_KEY") or env.get("OPENAI_API_KEY")
        api_base = env.get("OPENAI_API_BASE") or "https://openrouter.ai/api/v1"
        if api_key:
            url = api_base.rstrip('/') + "/chat/completions"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": model.replace("openrouter/", ""),
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
            }
            backoff = 1.0
            for attempt in range(3):
                try:
                    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
                    if resp.status_code == 200:
                        data = resp.json()
                        content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
                        if isinstance(content, str) and content.strip():
                            return content
                    elif 500 <= resp.status_code < 600:
                        # server error; retry
                        pass
                except Exception:
                    pass
                import time as _t
                _t.sleep(backoff)
                backoff *= 2
    except Exception:
        pass

    # 2) aider CLI if installed
    try:
        if shutil.which("aider") is not None:
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
                f.write(prompt)
                msg_path = f.name
            cmd = [
                "aider", "--no-pretty", "--no-stream", "--yes-always", "--no-git",
                "--edit-format", "whole", "--model", model, "--message-file", msg_path
            ]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            out = (p.stdout or "") + (p.stderr or "")
            if out.strip():
                return out
    except subprocess.TimeoutExpired:
        pass
    except Exception:
        pass

    # 3) ollama CLI if available and model startswith 'ollama/'
    try:
        if shutil.which("ollama") is not None:
            m = model.replace("ollama/", "")
            p = subprocess.run(["ollama", "run", m, prompt], capture_output=True, text=True, timeout=timeout)
            out = (p.stdout or "") + (p.stderr or "")
            if out.strip():
                return out
    except subprocess.TimeoutExpired:
        pass
    except Exception:
        pass

    # Final fallback
    return "{}"


SYSTEM_INSTRUCTIONS = (
    "You are a JSON-only agent. Output STRICT JSON, no prose. "
    "Given a natural language description of a new action, produce two fields: inputSchema and outputSchema. "
    "Schemas must be JSON Schema Draft 2020-12 fragments describing objects. Use additionalProperties false by default, "
    "and include required fields when obvious."
)

PROMPT_TEMPLATE = (
    """
{system}

Action description:
"""
)


def main() -> None:
    ap = argparse.ArgumentParser(description="Synthesize input/output schemas for a new action")
    ap.add_argument("--desc", help="Natural language description of the action")
    ap.add_argument("--desc-file", help="Path to a file containing the description")
    ap.add_argument("--model", default="openrouter/meta-llama/llama-3.3-70b-instruct:free")
    args = ap.parse_args()

    if not (args.desc or args.desc_file):
        print("{}")
        raise SystemExit(2)

    desc = args.desc
    if args.desc_file and os.path.exists(args.desc_file):
        desc = open(args.desc_file, "r", encoding="utf-8").read()

    prompt = PROMPT_TEMPLATE.format(system=SYSTEM_INSTRUCTIONS) + (desc or "") + "\nOutput keys: inputSchema, outputSchema\n"

    # Call LLM if configured; otherwise fallback to permissive defaults
    model = args.model
    out = llm_complete(model, prompt, timeout=120) if os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY") else "{}"

    # Try to parse JSON from output
    try:
        # Extract last JSON object in the output
        start = out.find("{")
        end = out.rfind("}")
        data: Dict[str, Any] = json.loads(out[start:end+1]) if start >= 0 and end > start else {}
    except Exception:
        data = {}

    input_schema = data.get("inputSchema") or {"type": "object", "additionalProperties": False, "properties": {}, "required": []}
    output_schema = data.get("outputSchema") or {"type": "object", "additionalProperties": False, "properties": {}, "required": []}

    print(json.dumps({"inputSchema": input_schema, "outputSchema": output_schema}))


if __name__ == "__main__":
    main()
