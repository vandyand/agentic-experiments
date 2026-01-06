#!/usr/bin/env python
"""
Minimal Python MCP host that:

- Reads a JSON config file describing MCP servers (command, args, env).
- Starts each server over stdio and performs the MCP handshake.
- Exposes a small CLI to:
  - list-servers
  - list-tools <server>
  - call-tool <server> <tool> --args-json '{...}'

This is intentionally simple so higher-level agents / flows can treat it
as an automatable control plane by editing the JSON config and invoking
this script.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Awaitable, Callable

try:
    from mcp.client.stdio import StdioServerParameters, stdio_client
    from mcp.client.sse import sse_client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.client.session import ClientSession
except ImportError as e:  # pragma: no cover - import error is surfaced nicely
    sys.stderr.write(
        "ERROR: Python package 'mcp' is not installed.\n"
        "Install it with, for example:\n"
        "  pip install mcp\n\n"
    )
    raise


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = REPO_ROOT / "mcp_host" / "config.json"
LOG = logging.getLogger("mcp_host")


@dataclass
class ServerConfig:
    name: str
    command: str
    args: List[str]
    env: Dict[str, str]
    # Transport can be:
    # - "stdio": spawn a process and talk over stdin/stdout (default)
    # - "sse": connect to an existing HTTP/SSE endpoint (e.g. Playwright MCP HTTP server)
    transport: str = "stdio"
    # For non-stdio transports (e.g. SSE), this is the endpoint URL.
    url: Optional[str] = None

    @classmethod
    def from_dict(cls, name: str, data: Dict[str, Any]) -> "ServerConfig":
        return cls(
            name=name,
            command=data["command"],
            args=list(data.get("args", [])),
            env={k: str(v) for k, v in data.get("env", {}).items()},
            transport=str(data.get("transport", "stdio")),
            url=data.get("url"),
        )


async def load_config(path: Path) -> Dict[str, ServerConfig]:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    servers = {}
    for name, data in raw.get("servers", {}).items():
        servers[name] = ServerConfig.from_dict(name, data)
    return servers


def save_config(path: Path, servers: Dict[str, ServerConfig]) -> None:
    """Persist server configs back to JSON."""
    payload = {
        "servers": {
            name: {
                "command": cfg.command,
                "args": cfg.args,
                "env": cfg.env,
                "transport": cfg.transport,
                **({"url": cfg.url} if cfg.url else {}),
            }
            for name, cfg in servers.items()
        }
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")


async def with_session(
    cfg: ServerConfig,
    op: Callable[[ClientSession], Awaitable[Any]],
    init_timeout: float = 30.0,
    op_timeout: float = 60.0,
    ) -> Any:
    """
    Initialize a ClientSession against the configured MCP server, run `op(session)`
    with timeouts, then shut down.

    - For transport == "stdio", this spawns a process and talks over stdin/stdout.
    - For transport == "sse", this connects to an existing HTTP/SSE endpoint (e.g. Playwright MCP).
    """

    if cfg.transport == "sse":
        if not cfg.url:
            raise SystemExit(f"Server '{cfg.name}' is configured with transport='sse' but no 'url' field.")

        LOG.info("Connecting to MCP server '%s' over SSE: %s", cfg.name, cfg.url)
        async with sse_client(cfg.url) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            try:
                LOG.info("Initializing session for '%s' (timeout %.1fs)", cfg.name, init_timeout)
                await asyncio.wait_for(session.initialize(), timeout=init_timeout)
            except asyncio.TimeoutError:
                LOG.error("Timed out initializing MCP server '%s'", cfg.name)
                raise

            try:
                LOG.info("Running operation against '%s' (timeout %.1fs)", cfg.name, op_timeout)
                return await asyncio.wait_for(op(session), timeout=op_timeout)
            finally:
                await session.aclose()

    if cfg.transport == "streamable_http":
        if not cfg.url:
            raise SystemExit(f"Server '{cfg.name}' is configured with transport='streamable_http' but no 'url' field.")

        LOG.info("Connecting to MCP server '%s' over Streamable HTTP: %s", cfg.name, cfg.url)
        async with streamable_http_client(cfg.url) as (read_stream, write_stream, _get_session_id):
            session = ClientSession(read_stream, write_stream)
            try:
                LOG.info("Initializing session for '%s' (timeout %.1fs)", cfg.name, init_timeout)
                await asyncio.wait_for(session.initialize(), timeout=init_timeout)
            except asyncio.TimeoutError:
                LOG.error("Timed out initializing MCP server '%s'", cfg.name)
                raise

            try:
                LOG.info("Running operation against '%s' (timeout %.1fs)", cfg.name, op_timeout)
                return await asyncio.wait_for(op(session), timeout=op_timeout)
            finally:
                await session.aclose()

    # Default: stdio transport (spawn process).
    LOG.info("Starting MCP server '%s': %s %s", cfg.name, cfg.command, " ".join(cfg.args))
    params = StdioServerParameters(
        command=cfg.command,
        args=cfg.args,
        env={**os.environ, **cfg.env},
    )
    async with stdio_client(params) as (read_stream, write_stream):
        session = ClientSession(read_stream, write_stream)
        try:
            LOG.info("Initializing session for '%s' (timeout %.1fs)", cfg.name, init_timeout)
            await asyncio.wait_for(session.initialize(), timeout=init_timeout)
        except asyncio.TimeoutError:
            LOG.error("Timed out initializing MCP server '%s'", cfg.name)
            raise

        try:
            LOG.info("Running operation against '%s' (timeout %.1fs)", cfg.name, op_timeout)
            return await asyncio.wait_for(op(session), timeout=op_timeout)
        finally:
            await session.aclose()


async def cmd_list_servers(config_path: Path) -> None:
    servers = await load_config(config_path)
    for name in sorted(servers.keys()):
        print(name)


async def cmd_list_tools(config_path: Path, server_name: str) -> None:
    servers = await load_config(config_path)
    if server_name not in servers:
        raise SystemExit(f"Unknown server '{server_name}'. Known: {', '.join(servers)}")

    def _op(session: ClientSession):
        return session.list_tools()

    tools = await with_session(servers[server_name], _op)
    for t in tools.tools:
        print(t.name)


async def cmd_call_tool(
    config_path: Path,
    server_name: str,
    tool_name: str,
    args_json: Optional[str],
) -> None:
    servers = await load_config(config_path)
    if server_name not in servers:
        raise SystemExit(f"Unknown server '{server_name}'. Known: {', '.join(servers)}")

    args_obj: Dict[str, Any] = {}
    if args_json:
        try:
            args_obj = json.loads(args_json)
        except json.JSONDecodeError as e:
            raise SystemExit(f"Invalid --args-json: {e}") from e

    def _op(session: ClientSession):
        return session.call_tool(tool_name, arguments=args_obj)

    result = await with_session(servers[server_name], _op)
    # Print raw JSON so callers can parse it.
    json.dump(result.model_dump(), sys.stdout, indent=2)
    print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Minimal MCP host with JSON-configured servers."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to MCP host config JSON (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level for host diagnostics",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list-servers", help="List configured MCP servers")

    p_list_tools = sub.add_parser("list-tools", help="List tools for a server")
    p_list_tools.add_argument("server", help="Server name from config")

    p_call = sub.add_parser("call-tool", help="Call a tool on a server")
    p_call.add_argument("server", help="Server name from config")
    p_call.add_argument("tool", help="Tool name to call")
    p_call.add_argument(
        "--args-json",
        help="JSON object with tool arguments, e.g. '{\"query\": \"foo\"}'",
    )

    p_add = sub.add_parser("add-server", help="Add or update a server in config.json")
    p_add.add_argument("name", help="Logical server name")
    p_add.add_argument("--exec", required=True, help="Executable to start the MCP server")
    p_add.add_argument(
        "--args-json",
        default="[]",
        help="JSON array of command-line args, e.g. '[\"-y\",\"@modelcontextprotocol/server-filesystem\",\".\"]'",
    )
    p_add.add_argument(
        "--env-json",
        default="{}",
        help="JSON object of env vars, e.g. '{\"OPENAI_API_KEY\": \"...\"}'",
    )

    p_rm = sub.add_parser("remove-server", help="Remove a server from config.json")
    p_rm.add_argument("name", help="Logical server name to remove")

    return parser


def main(argv: Optional[List[str]] = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    cmd = args.command
    config_path: Path = args.config

    if cmd == "list-servers":
        asyncio.run(cmd_list_servers(config_path))
    elif cmd == "list-tools":
        asyncio.run(cmd_list_tools(config_path, args.server))
    elif cmd == "call-tool":
        asyncio.run(
            cmd_call_tool(
                config_path=config_path,
                server_name=args.server,
                tool_name=args.tool,
                args_json=args.args_json,
            )
        )
    elif cmd == "add-server":
        # Parse args/env JSON and upsert server entry.
        try:
            args_list = json.loads(args.args_json)
            if not isinstance(args_list, list):
                raise ValueError("args-json must be a JSON array")
            env_obj = json.loads(args.env_json)
            if not isinstance(env_obj, dict):
                raise ValueError("env-json must be a JSON object")
        except ValueError as e:
            parser.error(str(e))

        # Load existing (if any), upsert, and save.
        if config_path.exists():
            servers = asyncio.run(load_config(config_path))
        else:
            servers = {}
        servers[args.name] = ServerConfig(
            name=args.name,
            command=args.exec,
            args=args_list,
            env={k: str(v) for k, v in env_obj.items()},
        )
        save_config(config_path, servers)
        LOG.info("Server '%s' saved to %s", args.name, config_path)
    elif cmd == "remove-server":
        if not config_path.exists():
            parser.error(f"Config file {config_path} does not exist")
        servers = asyncio.run(load_config(config_path))
        if args.name not in servers:
            parser.error(f"Server '{args.name}' not found in {config_path}")
        del servers[args.name]
        save_config(config_path, servers)
        LOG.info("Server '%s' removed from %s", args.name, config_path)
    else:  # pragma: no cover - argparse guarantees we don't get here
        parser.error(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()

