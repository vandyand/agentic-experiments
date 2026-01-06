from pathlib import Path

from mcp_tools import MCPError, call_mcp_tool


def main() -> None:
    root = Path(__file__).resolve().parent
    host_script = root / "mcp_host" / "host.py"
    if not host_script.is_file():
        print("mcp_host/host.py not found; skipping MCP smoke test.")
        return

    print("Calling demo_echo via MCP host...")
    try:
        result = call_mcp_tool("demo", "demo_echo", {"message": "hello from mcp"})
    except MCPError as e:
        print("MCP demo_echo call failed:", e)
        return

    print("demo_echo result:", result)


if __name__ == "__main__":
    main()

