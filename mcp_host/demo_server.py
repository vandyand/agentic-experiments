#!/usr/bin/env python
"""
Minimal local MCP demo server for testing the Python MCP host.

It exposes two simple tools:
- demo_echo: echoes back a message
- demo_add: adds two numbers

This server runs over stdio and is intended to be launched by mcp_host/host.py.
"""

from __future__ import annotations

import anyio
from mcp.server import Server
from mcp.server.models import InitializationOptions
from mcp.types import ServerCapabilities
from mcp.server.stdio import stdio_server


server = Server("demo")


@server.list_tools()
async def list_tools() -> list:
    return [
        {
            "name": "demo_echo",
            "description": "Echo a message back to the caller.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "message": {"type": "string"},
                },
                "required": ["message"],
            },
        },
        {
            "name": "demo_add",
            "description": "Add two numbers and return the sum.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
            },
        },
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> dict:
    if name == "demo_echo":
        return {"message": str(arguments.get("message", ""))}
    if name == "demo_add":
        a = float(arguments.get("a", 0))
        b = float(arguments.get("b", 0))
        return {"sum": a + b}
    raise ValueError(f"Unknown tool: {name}")


async def main() -> None:
    async with stdio_server() as (read_stream, write_stream):
        init_opts = InitializationOptions(
            server_name="demo",
            server_version="0.1.0",
            capabilities=ServerCapabilities(),
        )
        await server.run(read_stream, write_stream, init_opts)


if __name__ == "__main__":
    anyio.run(main)

