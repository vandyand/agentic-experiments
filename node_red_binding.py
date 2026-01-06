import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from capabilities import CapabilityRegistry


ROOT = Path(__file__).resolve().parent


@dataclass
class NodeRedTool:
    id: str
    type: str
    name: str
    category: str
    description: str
    config: Dict[str, Any]


def load_tool_registry(path: Path) -> List[NodeRedTool]:
    data = json.loads(path.read_text(encoding="utf-8"))
    tools: List[NodeRedTool] = []
    for t in data.get("tools", []):
        tools.append(
            NodeRedTool(
                id=t.get("id", ""),
                type=t.get("type", ""),
                name=t.get("name", ""),
                category=t.get("category", ""),
                description=t.get("description", ""),
                config=t.get("config", {}),
            )
        )
    return tools


def score_match(capability_name: str, capability_tags: List[str], tool: NodeRedTool) -> int:
    """Very simple string-based relevance score between a capability and a Node-RED tool.

    This is intentionally dumb and deterministic; we can replace it later with
    embeddings or schema-aware matching.
    """
    score = 0
    name_lower = capability_name.lower()
    tags_lower = [t.lower() for t in capability_tags]

    tool_name = tool.name.lower()
    tool_type = tool.type.lower()

    # Name keyword overlap
    for token in name_lower.split():
        if token and token in tool_name:
            score += 2

    # Tag overlap
    for tag in tags_lower:
        if tag and (tag in tool_name or tag in tool_type):
            score += 3

    # Prefer HTTP-related tools for email-like capabilities as a heuristic.
    if "email" in name_lower and "http" in tool_type:
        score += 5

    return score


def suggest_bindings(cap_index: Path, tool_registry_path: Path, top_k: int = 3) -> None:
    registry = CapabilityRegistry.from_index(cap_index)
    tools = load_tool_registry(tool_registry_path)

    if not registry.all():
        print("No capabilities loaded from index; nothing to bind.")
        return
    if not tools:
        print("No Node-RED tools found; nothing to bind.")
        return

    print(f"Loaded {len(registry.all())} capabilities and {len(tools)} Node-RED tools.")

    for cap in registry.all():
        print(f"\nCapability {cap.capability_id} ({cap.name}) [tags={', '.join(cap.tags) or '(none)'}]")
        scored: List[tuple[int, NodeRedTool]] = []
        for tool in tools:
            s = score_match(cap.name, cap.tags, tool)
            if s > 0:
                scored.append((s, tool))

        if not scored:
            print("  No plausible Node-RED tools found by simple heuristic.")
            continue

        scored.sort(key=lambda x: x[0], reverse=True)
        for score, tool in scored[:top_k]:
            print(
                f"  score={score:2d} -> tool id={tool.id} type={tool.type} name={tool.name!r} category={tool.category!r}"
            )


if __name__ == "__main__":
    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    tool_registry = ROOT / "x40_schemas" / "node_red" / "flows" / "basic_flow_tool_registry.json"

    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")
    if not tool_registry.is_file():
        raise SystemExit(f"Missing tool registry: {tool_registry}")

    suggest_bindings(cap_index, tool_registry)
