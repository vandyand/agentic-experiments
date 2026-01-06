import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from capabilities import CapabilityRegistry
from evaluation import suggest_capability_improvements


ROOT = Path(__file__).resolve().parent


@dataclass
class ToolSuggestion:
    capability_id: str
    tool_id: str
    tool_name: str
    score: int


def _iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _load_tool_registry(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        raise SystemExit(f"Missing Node-RED tool registry: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    tools = data.get("tools") or []
    return [t for t in tools if isinstance(t, dict)]


def _score_tool_for_capability(cap_name: str, cap_tags: List[str], tool_name: str, tool_desc: str) -> int:
    blob = (tool_name + " " + tool_desc).lower()
    score = 0
    for tok in cap_name.lower().split():
        if tok and tok in blob:
            score += 2
    for tag in cap_tags:
        t = tag.lower()
        if t and t in blob:
            score += 3
    return score


def discover_tools_for_underperforming_capabilities(
    tool_registry_path: Path | None = None,
) -> List[ToolSuggestion]:
    """Suggest Node-RED tools for underperforming capabilities.

    Uses a simple text-based scoring between capability names/tags and
    tool names/descriptions, and writes results to runs/tool_discovery.jsonl.
    """
    if tool_registry_path is None:
        tool_registry_path = ROOT / "node_red_tool_registry_basic.json"

    tools = _load_tool_registry(tool_registry_path)

    # Underperforming capabilities from recent history.
    improvements = suggest_capability_improvements()
    underperforming = list(improvements.get("underperforming", []))

    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")
    registry = CapabilityRegistry.from_index(cap_index)

    suggestions: List[ToolSuggestion] = []
    out_path = ROOT / "runs" / "tool_discovery.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    for cap_id in underperforming:
        cap = registry.get(cap_id)
        if not cap:
            continue

        best: List[Tuple[int, Dict[str, Any]]] = []
        for tool in tools:
            t_name = str(tool.get("name", ""))
            t_desc = str(tool.get("description", ""))
            s = _score_tool_for_capability(cap.name, cap.tags, t_name, t_desc)
            if s > 0:
                best.append((s, tool))

        if not best:
            continue

        best.sort(key=lambda x: x[0], reverse=True)
        top = best[:3]

        for score, tool in top:
            suggestion = ToolSuggestion(
                capability_id=cap.capability_id,
                tool_id=str(tool.get("id", "")),
                tool_name=str(tool.get("name", "")),
                score=score,
            )
            suggestions.append(suggestion)

            record = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "capability_id": suggestion.capability_id,
                "tool_id": suggestion.tool_id,
                "tool_name": suggestion.tool_name,
                "score": suggestion.score,
                "tool_registry_path": str(tool_registry_path),
            }
            with out_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")

    return suggestions


if __name__ == "__main__":
    suggs = discover_tools_for_underperforming_capabilities()
    print(
        json.dumps(
            [
                {
                    "capability_id": s.capability_id,
                    "tool_id": s.tool_id,
                    "tool_name": s.tool_name,
                    "score": s.score,
                }
                for s in suggs
            ],
            indent=2,
        )
    )

