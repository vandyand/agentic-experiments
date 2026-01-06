#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict

ROOT = os.path.dirname(os.path.dirname(__file__))
REGISTRY_DIR = os.path.join(ROOT, "registry")
ACTIONS_DIR = os.path.join(ROOT, "actions")


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_registry_doc(plugin: str, action: str, version: str, title: str,
                      input_schema: Dict[str, Any], output_schema: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "kind": "plugin",
        "name": plugin,
        "versions": {
            action: {
                version: {
                    "title": title,
                    "requiredPermissions": [],
                    "inputSchema": input_schema,
                    "outputSchema": output_schema,
                    "drift": {"strictMode": False}
                }
            }
        }
    }


def make_handler_stub(plugin: str, action: str, version: str) -> str:
    action_ref = f"{plugin}.{action}"
    return f'''# Auto-generated action handler stub for {action_ref} ({version})
from typing import Dict, Any


def _handler(node: Dict[str, Any], resolved_input: Dict[str, Any]) -> Dict[str, Any]:
    # TODO: implement action logic
    # Use fields from resolved_input; must return a dict matching outputSchema
    raise NotImplementedError("Implement {action_ref} handler")


ACTIONS = {{
    "{action_ref}": _handler,
}}
'''


def main() -> None:
    ap = argparse.ArgumentParser(description="Scaffold a new action (registry + handler stub)")
    ap.add_argument("plugin", help="Plugin name, e.g., plugin.transform")
    ap.add_argument("action", help="Action name, e.g., tokenize")
    ap.add_argument("--version", default="v1", help="Schema version (default: v1)")
    ap.add_argument("--title", default="Custom Action", help="Human title for registry entry")
    ap.add_argument("--input-schema", help="JSON for inputSchema (default: empty object)")
    ap.add_argument("--output-schema", help="JSON for outputSchema (default: empty object)")
    args = ap.parse_args()

    input_schema = json.loads(args.input_schema) if args.input_schema else {"type": "object", "additionalProperties": True}
    output_schema = json.loads(args.output_schema) if args.output_schema else {"type": "object", "additionalProperties": True}

    # Registry file
    reg_name = f"{args.plugin}.{args.action}.{args.version}.json"
    reg_path = Path(REGISTRY_DIR) / reg_name
    reg_doc = make_registry_doc(args.plugin, args.action, args.version, args.title, input_schema, output_schema)
    write_file(reg_path, json.dumps(reg_doc, indent=2))

    # Handler stub
    handler_name = f"{args.plugin.replace('.', '_')}_{args.action}_{args.version}.py"
    handler_path = Path(ACTIONS_DIR) / handler_name
    write_file(handler_path, make_handler_stub(args.plugin, args.action, args.version))

    print("Created:")
    print("-", reg_path)
    print("-", handler_path)
    print("Next:")
    print("- Implement the handler stub. Runner auto-loads actions from automator/actions/*.py")
    print("- Validate and dry-run a workflow using the new action.")


if __name__ == "__main__":
    main()
