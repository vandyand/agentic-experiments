#!/usr/bin/env python
"""
Registry hydrator for MCP servers.

Given raw registry / README / docs text about an MCP server, this script:
- Uses the vetted-ish JSON Schema `mcp_registry_server_schema.json` to
  ask OpenAI to produce a structured server entry (id, name, runtime, startup).
- Maps that to an entry in `mcp_host/config.json` so the local MCP host
  can start and use the server via stdio.

Usage:

  # Pipe raw text (e.g. snippet from a registry or README)
  cat server_snippet.txt | \
    .venv/bin/python mcp_host/registry_hydrator.py \
      --name arxiv \
      --config mcp_host/config.json

This will:
  - Call `openai_json_of_schema.sh` with the mcp_registry_server_schema.
  - Parse the resulting JSON object.
  - Add/overwrite a `servers[name]` entry in the MCP host config using:
        command = startup.command
        args    = startup.args
        env     = {}  (can be edited manually later if needed)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict


REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "x40_schemas" / "openai_json_schemas" / "schemas" / "mcp_registry_server_schema.json"
HYDRATOR_SCRIPT = REPO_ROOT / "x40_schemas" / "openai_json_schemas" / "openai_json_of_schema.sh"
DEFAULT_CONFIG_PATH = REPO_ROOT / "mcp_host" / "config.json"


def load_config(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"servers": {}}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_config(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def sanitize_name(raw_id: str) -> str:
    """Turn an arbitrary id into a safe logical server name."""
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_id.strip())
    return base or "server"


def call_hydrator(raw_text: str) -> Dict[str, Any]:
    if not HYDRATOR_SCRIPT.is_file():
        raise SystemExit(f"Hydrator script not found: {HYDRATOR_SCRIPT}")
    if not SCHEMA_PATH.is_file():
        raise SystemExit(f"Schema file not found: {SCHEMA_PATH}")

    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY must be set in the environment for hydration.")

    message = (
        "You are given raw information about a single MCP server below.\n\n"
        "RAW INFO:\n"
        "-----\n"
        f"{raw_text}\n"
        "-----\n\n"
        "Using the JSON Schema 'mcp_registry_server_schema', infer the best possible "
        "structured description of this server. Return ONLY a JSON object that "
        "conforms to the schema; do not include extra commentary or multiple objects."
    )

    proc = subprocess.run(
        [
            "bash",
            str(HYDRATOR_SCRIPT),
            "--schema",
            str(SCHEMA_PATH),
            "--message",
            message,
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )

    if proc.returncode != 0:
        sys.stderr.write("Hydrator script failed:\n")
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise SystemExit(proc.returncode)

    text = proc.stdout.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        sys.stderr.write("Failed to parse hydrator output as JSON:\n")
        sys.stderr.write(text + "\n")
        raise SystemExit(f"JSON parse error: {e}") from e


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Hydrate raw MCP server info into mcp_host/config.json using OpenAI + JSON Schema."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to MCP host config.json (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "--name",
        help="Logical server name for config.json (default: derived from hydrated 'id').",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read raw server info from stdin (default if no --input file is provided).",
    )
    parser.add_argument(
        "--input",
        type=Path,
        help="Optional path to a file containing raw server info (text or JSON).",
    )

    args = parser.parse_args(argv)

    # Read raw text from either --input or stdin.
    if args.input:
        raw_text = args.input.read_text(encoding="utf-8")
    else:
        # Default: read from stdin until EOF.
        if sys.stdin.isatty():
            print("Enter raw MCP server info, then EOF (Ctrl-D):", file=sys.stderr)
        raw_text = sys.stdin.read()

    raw_text = raw_text.strip()
    if not raw_text:
        raise SystemExit("No raw input provided (stdin or --input).")

    hydrated = call_hydrator(raw_text)

    server_id = hydrated.get("id") or "server"
    logical_name = args.name or sanitize_name(server_id)
    startup = hydrated.get("startup") or {}
    command = startup.get("command")
    args_list = startup.get("args") or []

    if not command or not isinstance(command, str):
        raise SystemExit("Hydrated object did not contain a valid startup.command string.")
    if not isinstance(args_list, list) or not all(isinstance(a, str) for a in args_list):
        raise SystemExit("Hydrated object did not contain a valid startup.args array of strings.")

    config = load_config(args.config)
    servers = config.setdefault("servers", {})
    servers[logical_name] = {
        "command": command,
        "args": args_list,
        "env": {},
    }
    save_config(args.config, config)

    # Also echo the hydrated object for inspection.
    json.dump(hydrated, sys.stdout, indent=2)
    print()
    print(f"Saved server '{logical_name}' to {args.config}", file=sys.stderr)


if __name__ == "__main__":
    main()

