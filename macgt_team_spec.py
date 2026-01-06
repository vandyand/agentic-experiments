from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from jsonschema import Draft7Validator

from schema_tools import hydrate_schema
from macgt_architecture import AgentNodeConfig, EdgeConfig, TeamGraphConfig
from macgt_course import TeamDefinition


ROOT = Path(__file__).resolve().parent
TEAM_SPEC_SCHEMA_PATH = ROOT / "schemas" / "macgt" / "team_spec.json"


@dataclass
class MacgtTeamSpec:
    """Typed wrapper for the MacgtTeamSpec JSON object."""

    team_id: str
    description: str
    agents: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MacgtTeamSpec":
        return cls(
            team_id=str(data["team_id"]),
            description=str(data["description"]),
            agents=list(data.get("agents") or []),
            edges=list(data.get("edges") or []),
        )


def _load_team_spec_schema() -> Dict[str, Any]:
    with TEAM_SPEC_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


_TEAM_SPEC_SCHEMA: Dict[str, Any] | None = None
_TEAM_SPEC_VALIDATOR: Draft7Validator | None = None


def _get_team_spec_validator() -> Draft7Validator:
    global _TEAM_SPEC_SCHEMA, _TEAM_SPEC_VALIDATOR
    if _TEAM_SPEC_VALIDATOR is None:
        _TEAM_SPEC_SCHEMA = _load_team_spec_schema()
        _TEAM_SPEC_VALIDATOR = Draft7Validator(_TEAM_SPEC_SCHEMA)
    return _TEAM_SPEC_VALIDATOR


def validate_team_spec(data: Dict[str, Any]) -> None:
    validator = _get_team_spec_validator()
    validator.validate(data)


def hydrate_team_spec(description: str) -> MacgtTeamSpec:
    """Use gpt-5-nano + team_spec.json to instantiate a MacgtTeamSpec.

    This uses the same strict JSON-schema hydration pipeline as coding
    challenges, but targets the team-spec schema instead. The input
    `description` should describe the desired multi-agent team structure.
    """

    system_prompt = (
        "You are designing a multi-agent code generation team for the MACGT system.\n"
        "Given the high-level description below, instantiate a single JSON object\n"
        "that follows the MacgtTeamSpec schema. The team should:\n"
        "- Include at least two agents when multiple roles are clearly implied.\n"
        "- Use persona_kind='aider_codegen' for all agents.\n"
        "- Give each agent a distinct id and role string.\n"
        "- Wire edges to reflect the order of work (e.g., spec-writer -> coder -> reviewer).\n"
        "Return STRICT JSON, no prose.\n"
    )

    message = f"{system_prompt}\nHigh-level team description:\n{description}\n"

    raw = hydrate_schema(TEAM_SPEC_SCHEMA_PATH, message)
    validate_team_spec(raw)
    return MacgtTeamSpec.from_dict(raw)


def team_spec_to_team_definition(spec: MacgtTeamSpec) -> TeamDefinition:
    """Convert a MacgtTeamSpec into a TeamDefinition + TeamGraphConfig."""

    agents: List[AgentNodeConfig] = []
    for a in spec.agents:
        persona_kind = a.get("persona_kind")
        if persona_kind != "aider_codegen":
            raise ValueError(f"Unsupported persona_kind {persona_kind!r} in MacgtTeamSpec")
        params = a.get("params") or {}
        agents.append(
            AgentNodeConfig(
                id=str(a["id"]),
                persona_id=str(a["persona_kind"]) + "_" + str(a["id"]),
                role=str(a["role"]),
                params=params,
            )
        )

    edges: List[EdgeConfig] = []
    for e in spec.edges:
        edges.append(
            EdgeConfig(
                source=str(e["source"]),
                target=str(e["target"]),
                kind=str(e["kind"]),
            )
        )

    cfg = TeamGraphConfig(
        id=spec.team_id,
        agents=agents,
        edges=edges,
        metadata={"description": spec.description, "kind": "macgt_spec"},
    )

    return TeamDefinition(id=spec.team_id, config=cfg, description=spec.description)


if __name__ == "__main__":
    example_desc = (
        "A three-stage code generation team where:\n"
        "- A 'spec-writer' agent refines the natural-language problem into a crisp spec\n"
        "- A 'coder' agent writes Python code using that spec\n"
        "- A 'reviewer' agent inspects the code and suggests improvements.\n"
        "The flow should be spec-writer -> coder -> reviewer."
    )
    spec = hydrate_team_spec(example_desc)
    print(json.dumps(spec.__dict__, indent=2))
    team_def = team_spec_to_team_definition(spec)
    print(json.dumps(team_def.config.to_json(), indent=2))

