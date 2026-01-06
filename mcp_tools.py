import json
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


ROOT = Path(__file__).resolve().parent


class MCPError(RuntimeError):
    """Raised when an MCP tool invocation fails."""


def call_mcp_tool(
    server: str,
    tool_name: str,
    args: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Call a tool on a configured MCP server via the local host.

    This is a thin wrapper around:
        python3 mcp_host/host.py call-tool <server> <tool> --args-json '{}'

    It returns the parsed JSON result or raises MCPError on failure.
    """

    if args is None:
        args = {}

    host_script = ROOT / "mcp_host" / "host.py"
    if not host_script.is_file():
        raise MCPError(f"MCP host script not found at {host_script}")

    cmd = [
        "python3",
        str(host_script),
        "--log-level",
        "ERROR",
        "call-tool",
        server,
        tool_name,
        "--args-json",
        json.dumps(args),
    ]

    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise MCPError(
            f"mcp_host call failed (server={server!r}, tool={tool_name!r}): "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )

    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:  # pragma: no cover - defensive
        raise MCPError(
            f"Failed to parse MCP JSON response from server={server!r}, tool={tool_name!r}: {exc}"
        ) from exc


