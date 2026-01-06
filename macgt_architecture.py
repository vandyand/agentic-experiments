from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent_persona import AgentMessage, get_persona


ROOT = Path(__file__).resolve().parent


@dataclass
class AgentNodeConfig:
    """Configuration for a single agent node in a MACGT graph.

    - id: unique identifier within the graph
    - persona_id: id of the underlying AgentPersona (see agent_persona.bootstrap_default_personas)
    - role: human-readable role (e.g., 'spec-writer', 'coder', 'tester', 'reviewer')
    - params: optional free-form config for this node (e.g., difficulty bias, style prefs)
    """

    id: str
    persona_id: str
    role: str
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EdgeConfig:
    """Directed edge between agent nodes.

    - source: id of upstream node
    - target: id of downstream node
    - kind: semantic label (e.g., 'spec', 'code', 'review', 'meta')
    """

    source: str
    target: str
    kind: str = "message"


@dataclass
class TeamGraphConfig:
    """Declarative description of a MACGT (multi-agent codegen team) graph."""

    id: str
    agents: List[AgentNodeConfig]
    edges: List[EdgeConfig]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: Dict[str, Any]) -> "TeamGraphConfig":
        agents = [AgentNodeConfig(**a) for a in data.get("agents", [])]
        edges = [EdgeConfig(**e) for e in data.get("edges", [])]
        meta = data.get("metadata") or {}
        return cls(id=data["id"], agents=agents, edges=edges, metadata=meta)


@dataclass
class TeamRunResult:
    """Lightweight record of a single MACGT run over a coding challenge."""

    team_id: str
    challenge_id: str
    success: bool
    score: float
    details: Dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> Dict[str, Any]:
        return asdict(self)


class TeamGraphRuntime:
    """Runtime that executes a TeamGraphConfig over a single challenge.

    This is intentionally minimal scaffolding:
    - A single `run_once` call represents one pass over a challenge.
    - Messages flow along edges in topological order.
    - Each node receives at most one incoming message for now (first one wins).
    - The final "sink" node's output is treated as the team result.

    Higher-level evolutionary logic (challenge courses, populations of teams,
    mutation/crossover) can build on top of this runtime.
    """

    def __init__(self, config: TeamGraphConfig) -> None:
        self.config = config
        self._agents_by_id: Dict[str, AgentNodeConfig] = {a.id: a for a in config.agents}
        self._incoming_edges: Dict[str, List[EdgeConfig]] = {}
        self._outgoing_edges: Dict[str, List[EdgeConfig]] = {}
        for e in config.edges:
            self._outgoing_edges.setdefault(e.source, []).append(e)
            self._incoming_edges.setdefault(e.target, []).append(e)

    def _topological_order(self) -> List[str]:
        """Very small DAG-style topo sort; cycles are not supported."""
        indegree: Dict[str, int] = {a.id: 0 for a in self.config.agents}
        for e in self.config.edges:
            indegree[e.target] = indegree.get(e.target, 0) + 1
        queue = [node_id for node_id, deg in indegree.items() if deg == 0]
        order: List[str] = []
        while queue:
            nid = queue.pop(0)
            order.append(nid)
            for e in self._outgoing_edges.get(nid, []):
                indegree[e.target] -= 1
                if indegree[e.target] == 0:
                    queue.append(e.target)
        # If there are cycles, some nodes will be missing; we ignore them for now.
        return order

    def run_once(
        self,
        challenge: Dict[str, Any],
        challenge_id: Optional[str] = None,
    ) -> TeamRunResult:
        """Execute a single pass of the team graph over a coding challenge.

        For now, we treat the first node in topological order as the entrypoint and
        send it a single `challenge` message; downstream nodes receive messages
        propagated along edges, always taking the first outbound message (if any).
        """
        topo = self._topological_order()
        if not topo:
            raise ValueError("TeamGraphConfig has no agents")

        messages_by_node: Dict[str, Optional[AgentMessage]] = {nid: None for nid in topo}

        entry_id = topo[0]
        entry_cfg = self._agents_by_id[entry_id]
        extra_instructions = entry_cfg.params.get("extra_instructions")
        entry_payload: Dict[str, Any] = {"challenge": challenge}
        if extra_instructions:
            entry_payload["instructions"] = extra_instructions
        messages_by_node[entry_id] = AgentMessage(
            kind="coding_challenge",
            payload=entry_payload,
            source="macgt_runtime",
            target=entry_cfg.persona_id,
        )

        last_output: Optional[AgentMessage] = None

        for node_id in topo:
            incoming = messages_by_node.get(node_id)
            node_cfg = self._agents_by_id[node_id]
            persona = get_persona(node_cfg.persona_id)
            if persona is None:
                # Skip nodes that are not currently registered.
                continue

            outgoing = persona.tick(incoming)
            if outgoing:
                # For now, just take the first message as the node's primary output.
                primary = outgoing[0]
                last_output = primary
                for e in self._outgoing_edges.get(node_id, []):
                    if e.target in messages_by_node and messages_by_node[e.target] is None:
                        messages_by_node[e.target] = AgentMessage(
                            kind=primary.kind,
                            payload=primary.payload,
                            source=node_cfg.persona_id,
                            target=self._agents_by_id[e.target].persona_id,
                        )

        # Placeholder scoring: success if last_output exists; score is 1.0 in that case.
        success = last_output is not None
        score = 1.0 if success else 0.0
        result_details: Dict[str, Any] = {
            "last_message": {
                "kind": last_output.kind,
                "payload": last_output.payload,
                "source": last_output.source,
                "target": last_output.target,
            }
            if last_output
            else None,
            "topological_order": topo,
        }

        challenge_id = challenge_id or str(challenge.get("id") or challenge.get("slug") or "unknown")
        result = TeamRunResult(
            team_id=self.config.id,
            challenge_id=challenge_id,
            success=success,
            score=score,
            details=result_details,
        )
        self._log_run(result)
        return result

    @staticmethod
    def _runs_path() -> Path:
        path = ROOT / "runs" / "macgt_runs.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _log_run(self, result: TeamRunResult) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "team": self.config.to_json(),
            "result": result.to_json(),
        }
        path = self._runs_path()
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")


if __name__ == "__main__":
    # Minimal smoke test: construct a trivial two-node team and run a dummy challenge.
    # This assumes that the underlying personas have been bootstrapped elsewhere.
    try:
        from agent_persona import bootstrap_default_personas

        bootstrap_default_personas()
    except Exception:
        # Best-effort; in direct module execution we only care that imports succeed.
        pass

    dummy_team = TeamGraphConfig(
        id="example_team",
        agents=[
            AgentNodeConfig(id="spec", persona_id="overseer", role="spec-writer"),
            AgentNodeConfig(id="research", persona_id="web_research", role="researcher"),
        ],
        edges=[EdgeConfig(source="spec", target="research", kind="handoff")],
        metadata={"kind": "demo"},
    )
    runtime = TeamGraphRuntime(dummy_team)
    dummy_challenge = {
        "id": "demo-1",
        "description": "Demo coding challenge used for MACGT architecture smoke test.",
    }
    try:
        res = runtime.run_once(dummy_challenge)
        print(json.dumps(res.to_json(), indent=2))
    except Exception as exc:  # pragma: no cover - smoke-only path
        print(f"MACGT_SMOKE_TEST_FAILED: {exc}")

