"""OpenAI JSON-schema hydrator wrapper for biomimicry.

This module delegates JSON Schema–constrained completions to the canonical
`openai_json_of_schema.sh` helper under `openai_json_schemas/`, which is
already heavily used and battle-tested elsewhere in this repo.

Key properties:
- Uses `gpt-5-mini` by default (overridable via `BIOMIMICRY_LLM_MODEL`).
- Expects `OPENAI_API_KEY` to be set in the environment (the script enforces it).
- Avoids re-implementing the Responses API wire format in Python; we simply
  shell out to the shared helper and parse its JSON stdout.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import subprocess
import tempfile


# Default OpenAI model for strict JSON-schema hydration.
# Can be overridden via BIOMIMICRY_LLM_MODEL for experiments.
# We standardize on gpt-5-nano for Schemaons and other JSON-mode calls
# for speed/cost, except for the separate schema-generation tooling under
# `openai_json_schemas/` which keeps its own defaults.
DEFAULT_MODEL = os.environ.get("BIOMIMICRY_LLM_MODEL", "gpt-5-nano")

REPO_ROOT = Path(__file__).resolve().parent.parent
OPENAI_SCHEMA_DIR = REPO_ROOT / "openai_json_schemas"
OPENAI_HYDRATOR = OPENAI_SCHEMA_DIR / "openai_json_of_schema.sh"


@dataclass
class LLMConfig:
    """Configuration for JSON-schema-constrained LLM calls."""

    model: str = DEFAULT_MODEL
    # Moderately conservative defaults to avoid long hangs during demos.
    # Bumped to 120s for more robust schema hydration on slower networks.
    timeout_sec: float = float(os.environ.get("BIOMIMICRY_LLM_TIMEOUT_SEC", "120"))
    max_retries: int = 1
    strict_schema: bool = True


class LLMBackendError(RuntimeError):
    """Raised when an LLM call fails or returns unusable JSON."""


class OpenAIJSONClient:
    """Minimal JSON-schema client for OpenAI Responses API.

    This is a thin wrapper around the `/v1/responses` endpoint using the same
    `text.format: {type: "json_schema", ...}` contract as
    `openai_json_of_schema.sh` under `x41_bkup/openai_json_schemas/`.
    """

    def __init__(self, config: Optional[LLMConfig] = None) -> None:
        self.config = config or LLMConfig()

    def complete_json(
        self,
        *,
        schema: Dict[str, Any],
        prompt: str,
        system_prompt: Optional[str] = None,
        extra_messages: Optional[object] = None,
        schema_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Hydrate a JSON instance via `openai_json_of_schema.sh`.

        Parameters
        ----------
        schema:
            JSON Schema object (dict) describing the expected output.
        prompt:
            Main user-facing prompt content (JSON payload etc.).
        system_prompt:
            Optional system-level instructions; if provided, it is prepended.
        extra_messages, schema_name:
            Currently unused; kept for API compatibility with previous client.
        """

        _ = extra_messages  # unused
        _ = schema_name

        if not OPENAI_HYDRATOR.is_file():
            raise LLMBackendError(
                f"OpenAI hydrator script not found at {OPENAI_HYDRATOR!s}; "
                "ensure `openai_json_schemas` is present at the repo root."
            )

        # Combine system and user prompts into a single message string.
        message = prompt if system_prompt is None else f"{system_prompt}\n\n{prompt}"

        # Write the schema and the message to temporary files for the hydrator.
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tmp_schema:
            json.dump(schema, tmp_schema)
            tmp_schema_path = Path(tmp_schema.name)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tmp_msg:
            tmp_msg.write(message)
            tmp_msg_path = Path(tmp_msg.name)

        last_error: Optional[Exception] = None
        try:
            for attempt in range(1, self.config.max_retries + 1):
                cmd = [
                    "bash",
                    str(OPENAI_HYDRATOR),
                    "--schema",
                    str(tmp_schema_path),
                    "--message-file",
                    str(tmp_msg_path),
                    "--model",
                    self.config.model,
                ]
                if self.config.strict_schema:
                    cmd.append("--strict")
                # Propagate timeout to the hydrator script (in seconds).
                cmd.extend(["--timeout", str(int(self.config.timeout_sec))])

                start_ts = time.time()
                try:
                    proc = subprocess.run(
                        cmd,
                        cwd=str(REPO_ROOT),
                        capture_output=True,
                        text=True,
                        timeout=self.config.timeout_sec,
                    )
                    elapsed = time.time() - start_ts
                except subprocess.TimeoutExpired as exc:
                    elapsed = time.time() - start_ts
                    last_error = exc
                    print(
                        f"[OpenAIJSONClient] timeout model={self.config.model} "
                        f"strict={self.config.strict_schema} "
                        f"attempt={attempt} "
                        f"timeout_sec={self.config.timeout_sec} "
                        f"elapsed_sec={elapsed:.2f}",
                        flush=True,
                    )
                    continue

                if proc.returncode != 0:
                    last_error = LLMBackendError(
                        f"openai_json_of_schema.sh failed (rc={proc.returncode}).\n"
                        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
                    )
                    print(
                        f"[OpenAIJSONClient] error rc={proc.returncode} "
                        f"model={self.config.model} strict={self.config.strict_schema} "
                        f"attempt={attempt} elapsed_sec={elapsed:.2f}",
                        flush=True,
                    )
                    continue

                text_out = (proc.stdout or "").strip()
                if not text_out:
                    last_error = LLMBackendError(
                        "openai_json_of_schema.sh returned empty output."
                    )
                    print(
                        f"[OpenAIJSONClient] empty-output model={self.config.model} "
                        f"strict={self.config.strict_schema} attempt={attempt} "
                        f"elapsed_sec={elapsed:.2f}",
                        flush=True,
                    )
                    continue

                try:
                    parsed = json.loads(text_out)
                except json.JSONDecodeError as exc:
                    last_error = exc
                    print(
                        f"[OpenAIJSONClient] json-decode-error model={self.config.model} "
                        f"strict={self.config.strict_schema} attempt={attempt} "
                        f"elapsed_sec={elapsed:.2f}",
                        flush=True,
                    )
                    continue

                # Successful parse: log timing and return.
                print(
                    f"[OpenAIJSONClient] success model={self.config.model} "
                    f"strict={self.config.strict_schema} attempt={attempt} "
                    f"elapsed_sec={elapsed:.2f}",
                    flush=True,
                )
                return parsed
        finally:
            try:
                tmp_schema_path.unlink(missing_ok=True)
                tmp_msg_path.unlink(missing_ok=True)
            except Exception:
                pass

        raise LLMBackendError(f"OpenAI JSON hydration failed after retries: {last_error}")


__all__ = ["DEFAULT_MODEL", "LLMConfig", "LLMBackendError", "OpenAIJSONClient"]

