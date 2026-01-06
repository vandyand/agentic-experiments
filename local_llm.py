import json
import os
from typing import Any, Dict, List, Optional

import requests


OLLAMA_HOST_DEFAULT = "http://localhost:11434"
LLAMA_MODEL_DEFAULT = os.environ.get("LOCAL_LLM_MODEL", "llama3.2:latest")


def _ollama_chat(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    api_base: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 512,
) -> str:
    """Minimal Ollama /api/chat wrapper.

    This is intentionally small and dependency-light so that agent personas or
    demo scripts can call a local model (e.g. llama3.2) without touching
    external APIs.
    """

    base = api_base or os.environ.get("OLLAMA_HOST", OLLAMA_HOST_DEFAULT)
    model_name = model or LLAMA_MODEL_DEFAULT

    url = f"{base.rstrip('/')}/api/chat"
    payload: Dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "options": {
            "temperature": float(temperature),
            "num_predict": int(max_tokens),
        },
        "stream": False,
    }

    resp = requests.post(url, json=payload, timeout=600)
    resp.raise_for_status()
    data = resp.json()

    # Ollama returns a single message in 'message'.
    msg = data.get("message") or {}
    content = msg.get("content")
    if isinstance(content, str):
        return content
    return json.dumps(content)


def llama3_2_complete(
    prompt: str,
    system: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 512,
    model: Optional[str] = None,
    api_base: Optional[str] = None,
) -> str:
    """High-level helper that runs the prompt through a local llama3.2 model.

    Example:
        from local_llm import llama3_2_complete
        out = llama3_2_complete("List 5 automatable digital services.")
    """

    messages: List[Dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    return _ollama_chat(
        messages=messages,
        model=model or "llama3.2:latest",
        api_base=api_base,
        temperature=temperature,
        max_tokens=max_tokens,
    )


__all__ = ["llama3_2_complete"]

