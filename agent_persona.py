import json
import os
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from evaluation import suggest_capability_improvements
from revenue_metrics import compute_revenue_snapshot
from web_tools import (
    brightdata_serp_search,
    brightdata_unblock_markdown,
    firecrawl_fetch_markdown,
    searxng_search,
    wikidata_sparql,
)
from browser_tools import (
    PLAYWRIGHT_TOOLS,
    execute_playwright_steps_sync,
    fetch_top_cs_ai_abstract_sync,
)
from vector_memory import VectorMemoryStore
from formal_reasoner import FormalReasoner, FormalReasonerError
from schema_tools import hydrate_schema


ROOT = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)


@dataclass
class AgentMessage:
    """A simple, schema-friendly message envelope passed between agents.

    - kind: high-level type of the message (e.g. "opportunity", "status", "command").
    - payload: arbitrary JSON-serializable content.
    - source: optional identifier of the sender (agent id, system, etc.).
    - target: optional identifier of the intended recipient persona or subsystem.
    """

    kind: str
    payload: Dict[str, Any]
    source: Optional[str] = None
    target: Optional[str] = None


class AgentPersona(ABC):
    """Base class for long-lived agent personas using spectate / mutate / dictate.

    A single "tick" of an agent is:
      1) spectate(incoming)  -> list[AgentMessage]
      2) mutate(events)      -> update internal state / memory (no external effects)
      3) dictate()           -> list[AgentMessage] to be dispatched to other agents or systems

    This is intentionally minimal and message-driven so it can be used both:
    - in HTTP handlers (one tick per request), and
    - in long-running "while True" loops that drain a queue or inbox.
    """

    def __init__(self, persona_id: str) -> None:
        self.persona_id = persona_id

    def spectate(self, incoming: Optional[AgentMessage]) -> List[AgentMessage]:
        """Normalize the incoming message into a list of events.

        Default behaviour: treat the single incoming message (if any) as the sole event.
        Subclasses can override to fan-out or enrich events as needed, but MUST NOT
        perform external side-effects here.
        """

        return [incoming] if incoming is not None else []

    @abstractmethod
    def mutate(self, events: List[AgentMessage]) -> None:
        """Update the persona's internal state / memory based on observed events.

        This phase is intended to be side-effect free beyond local logging/state
        (e.g. JSONL logs under runs/). External calls, network I/O, etc. should be
        triggered from dictate(), not mutate().
        """

    @abstractmethod
    def dictate(self) -> List[AgentMessage]:
        """Produce outbound messages and side-effect intents based on current state.

        The caller (HTTP layer, mission controller, etc.) is responsible for routing
        and executing any dictated messages.
        """

    def tick(self, incoming: Optional[AgentMessage]) -> List[AgentMessage]:
        """Run a single spectate → mutate → dictate cycle for this persona.

        This is the core "Ralph loop" unit of work and is intentionally small:
        exactly one incoming message (or None) per tick, plus whatever the
        persona decides to emit.
        """

        events = self.spectate(incoming)
        self.mutate(events)
        outgoing = self.dictate()

        _log_agent_exchange(self.persona_id, incoming, outgoing)
        return outgoing


def _log_agent_exchange(
    persona_id: str,
    incoming: Optional[AgentMessage],
    outgoing: List[AgentMessage],
) -> None:
    """Append a single agent tick (incoming + outgoing) to runs/agent_messages.jsonl."""

    runs_dir = ROOT / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / "agent_messages.jsonl"

    record: Dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "persona_id": persona_id,
        "incoming": None
        if incoming is None
        else {
            "kind": incoming.kind,
            "payload": incoming.payload,
            "source": incoming.source,
            "target": incoming.target,
        },
        "outgoing": [
            {
                "kind": m.kind,
                "payload": m.payload,
                "source": m.source,
                "target": m.target,
            }
            for m in outgoing
        ],
    }

    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


_PERSONAS: Dict[str, AgentPersona] = {}


def register_persona(persona: AgentPersona) -> None:
    """Register a persona instance under its persona_id."""

    _PERSONAS[persona.persona_id] = persona


def get_persona(persona_id: str) -> Optional[AgentPersona]:
    """Return a registered persona by id, or None if unknown."""

    return _PERSONAS.get(persona_id)


def all_personas() -> List[AgentPersona]:
    """Return all registered personas."""

    return list(_PERSONAS.values())


def _iter_jsonl(path: Path) -> List[Dict[str, Any]]:
    """Best-effort JSONL reader used by R&D personas.

    Returns a list for simplicity; current expected file sizes are small.
    """

    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


class MarketLandscapeMinerPersona(AgentPersona):
    """R&D persona that mines the scored web corpus for market opportunities.

    This persona reads `runs/market_resources_scored.jsonl`, samples a handful of
    high-scoring resources, and asks a local LLM to propose generic digital
    service opportunities (without anchoring on any specific platform brand
    names). Results are emitted as `market_opportunity` messages and also
    appended to `runs/market_opportunities.jsonl` for downstream consumers.
    """

    STATE_PATH = ROOT / "runs" / "market_insight_state.json"

    def __init__(self, persona_id: str = "market_landscape_miner", max_examples: int = 40) -> None:
        super().__init__(persona_id)
        self._pending_opportunities: List[Dict[str, Any]] = []
        self._max_examples = max_examples

    def _load_state(self) -> Dict[str, Any]:
        """Load persisted state for the market insight miner."""

        try:
            if self.STATE_PATH.is_file():
                data = json.loads(self.STATE_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {"seen_corpus_indices": []}

    def _save_state(self, state: Dict[str, Any]) -> None:
        """Persist miner state to disk."""

        state_dir = self.STATE_PATH.parent
        state_dir.mkdir(parents=True, exist_ok=True)
        serializable = {
            "seen_corpus_indices": list(
                {int(i) for i in state.get("seen_corpus_indices", []) if isinstance(i, (int, float))}
            ),
        }
        self.STATE_PATH.write_text(json.dumps(serializable, indent=2), encoding="utf-8")

    def _load_scored_resources(self, max_items: int | None = None) -> List[Dict[str, Any]]:
        runs_dir = ROOT / "runs"
        path = runs_dir / "market_resources_scored.jsonl"
        records = _iter_jsonl(path)
        if not records:
            print("[MarketLandscapeMinerPersona] No scored resources found at runs/market_resources_scored.jsonl")
            return []

        def _combined_score(rec: Dict[str, Any]) -> float:
            align = float(rec.get("alignment_score") or 0.0)
            nov = float(rec.get("novelty_score") or 0.0)
            return align * nov

        # Sort by combined score and then select records whose corpus_index has
        # not yet been used in prior insight runs. This gives us a "walk" down
        # the scored corpus over successive runs.
        records.sort(key=_combined_score, reverse=True)
        limit = max_items if max_items is not None else self._max_examples

        state = self._load_state()
        seen: set[int] = set()
        for idx in state.get("seen_corpus_indices", []):
            try:
                seen.add(int(idx))
            except (TypeError, ValueError):
                continue

        selected: List[Dict[str, Any]] = []
        newly_seen: set[int] = set()
        for rec in records:
            try:
                ci = int(rec.get("corpus_index"))
            except (TypeError, ValueError):
                ci = None
            if ci is None:
                continue
            if ci in seen:
                continue
            selected.append(rec)
            newly_seen.add(ci)
            if len(selected) >= limit:
                break

        # If we've exhausted all unseen corpus entries, fall back to the top-N
        # overall so repeated runs still do something sensible.
        if not selected:
            top = records[:limit]
            print(
                "[MarketLandscapeMinerPersona] All high-scoring corpus entries have been seen; "
                f"falling back to top {len(top)} examples."
            )
            return top

        # Persist updated seen set.
        state["seen_corpus_indices"] = list(seen | newly_seen)
        self._save_state(state)

        print(
            f"[MarketLandscapeMinerPersona] Loaded {len(records)} scored records, "
            f"selecting {len(selected)} unseen examples (limit={limit})"
        )
        return selected

    def _propose_opportunities(self, examples: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not examples:
            return []

        lines: List[str] = [
            "You are an R&D strategist for an autonomous digital agent company.",
            "You are given a sample of high-scoring web resources about digital services.",
            "Each resource is a potential hint about repeatable, monetizable work that",
            "could be automated or productized by autonomous software agents.",
            "",
            "Your task is to propose a small set of generic, platform-agnostic market",
            "opportunities. Focus on the underlying service patterns, not on any",
            "specific marketplace brand or website where they were observed.",
            "",
            "Input resources (each line is: index | title | url | alignment_score | novelty_score):",
        ]

        for i, ex in enumerate(examples, start=1):
            title = str(ex.get("title") or "").strip() or "(no title)"
            url = str(ex.get("url") or "").strip()
            align = float(ex.get("alignment_score") or 0.0)
            nov = float(ex.get("novelty_score") or 0.0)
            lines.append(f"- {i} | {title} | {url} | align={align:.2f} | novelty={nov:.2f}")

        message = "\n".join(lines)

        schema_dir = ROOT / "schemas" / "io"
        schema_path = schema_dir / "market_opportunities.json"

        print("[MarketLandscapeMinerPersona] Hydrating market_opportunities schema via OpenAI...")
        try:
            parsed = hydrate_schema(schema_path, message)
        except Exception as exc:
            print(f"[MarketLandscapeMinerPersona] ERROR during hydrate_schema: {exc}")
            return []

        opps_val = parsed.get("opportunities")
        if not isinstance(opps_val, list):
            print("[MarketLandscapeMinerPersona] Parsed object missing 'opportunities' list; got:", type(opps_val))
            return []

        cleaned: List[Dict[str, Any]] = []
        for raw in opps_val:
            if not isinstance(raw, dict):
                continue
            oid = str(raw.get("id") or "").strip()
            summary = str(raw.get("summary") or "").strip()
            if not oid or not summary:
                continue
            opp = {
                "id": oid,
                "summary": summary,
                "target_customer": str(raw.get("target_customer") or "").strip(),
                "job_to_be_done": str(raw.get("job_to_be_done") or "").strip(),
                "delivery_mode": str(raw.get("delivery_mode") or "").strip(),
                "evidence_urls": [str(u).strip() for u in raw.get("evidence_urls", []) if str(u).strip()],
            }
            cleaned.append(opp)

        print(f"[MarketLandscapeMinerPersona] Generated {len(cleaned)} opportunities")
        return cleaned

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev is None:
                continue
            if ev.kind not in ("start_market_insight_run", "start_research_session"):
                continue
            focus = ev.payload.get("focus")
            if ev.kind == "start_research_session" and focus not in (None, "market", "market_insights"):
                continue

            examples = self._load_scored_resources()
            opportunities = self._propose_opportunities(examples)
            self._pending_opportunities = opportunities

    def dictate(self) -> List[AgentMessage]:
        if not self._pending_opportunities:
            return []

        runs_dir = ROOT / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        opp_path = runs_dir / "market_opportunities.jsonl"

        # Load existing opportunities to avoid duplicate writes.
        existing_ids: set[str] = set()
        if opp_path.is_file():
            for rec in _iter_jsonl(opp_path):
                oid = rec.get("opportunity_id")
                if isinstance(oid, str) and oid:
                    existing_ids.add(oid)

        written = 0
        with opp_path.open("a", encoding="utf-8") as f:
            for opp in self._pending_opportunities:
                oid = opp.get("id")
                if not isinstance(oid, str) or not oid:
                    continue
                if oid in existing_ids:
                    print(f"[MarketLandscapeMinerPersona] Skipping already-recorded opportunity id={oid}")
                    continue
                record = {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "opportunity_id": oid,
                    "summary": opp.get("summary"),
                    "target_customer": opp.get("target_customer"),
                    "job_to_be_done": opp.get("job_to_be_done"),
                    "delivery_mode": opp.get("delivery_mode"),
                    "evidence_urls": opp.get("evidence_urls", []),
                    "source": "market_landscape_miner",
                }
                f.write(json.dumps(record) + "\n")
                existing_ids.add(oid)
                written += 1

        print(f"[MarketLandscapeMinerPersona] Wrote {written} new opportunities to runs/market_opportunities.jsonl")

        outgoing: List[AgentMessage] = []
        for opp in self._pending_opportunities:
            msg = AgentMessage(
                kind="market_opportunity",
                payload=opp,
                source=self.persona_id,
                target="market_opportunity_analyst",
            )
            outgoing.append(msg)

        self._pending_opportunities = []
        return outgoing


class OpportunityToolTaggerPersona(AgentPersona):
    """Persona that labels opportunities with required generic tools.

    This persona is intentionally ignorant of the current codebase and capabilities.
    It treats each opportunity as a generic digital service concept and proposes the
    abstract tools and building blocks that would be needed to execute it.
    """

    def __init__(self, persona_id: str = "opportunity_tool_tagger") -> None:
        super().__init__(persona_id)
        self._pending_requests: List[Dict[str, Any]] = []
        self._pending_results: List[Dict[str, Any]] = []

    def _infer_tools(self, opportunity: Dict[str, Any]) -> List[Dict[str, Any]]:
        summary = str(opportunity.get("summary") or "").strip()
        job = str(opportunity.get("job_to_be_done") or "").strip()
        delivery_mode = str(opportunity.get("delivery_mode") or "").strip()

        lines: List[str] = [
            "You are a systems architect helping design generic digital tools.",
            "You are given a single market opportunity for an autonomous agent company.",
            "Your task is to describe the abstract tools that would be needed to deliver",
            "this opportunity, without assuming anything about the existing codebase or",
            "current capabilities of the company.",
            "",
            "Focus on generic building blocks like:",
            "- data acquisition / APIs / scraping",
            "- data processing / transformation",
            "- automation / workflow orchestration",
            "- communication (email, chat, notifications)",
            "- analytics / reporting / monitoring",
            "- integrations with common SaaS or infrastructure services.",
            "",
            "Opportunity:",
            f"- Summary: {summary}",
            f"- Job to be done: {job or '(not specified)'}",
            f"- Delivery mode: {delivery_mode or '(not specified)'}",
        ]

        message = "\n".join(lines)

        schema_dir = ROOT / "schemas" / "io"
        schema_path = schema_dir / "market_opportunity_tools.json"

        print(f"[OpportunityToolTaggerPersona] Inferring tools for opportunity '{summary}'...")
        try:
            parsed = hydrate_schema(schema_path, message)
        except Exception as exc:
            print(f"[OpportunityToolTaggerPersona] ERROR during hydrate_schema: {exc}")
            return []

        tools_val = parsed.get("tools")
        if not isinstance(tools_val, list):
            print("[OpportunityToolTaggerPersona] Parsed object missing 'tools' list; got:", type(tools_val))
            return []

        cleaned: List[Dict[str, Any]] = []
        for raw in tools_val:
            if not isinstance(raw, dict):
                continue
            tid = str(raw.get("id") or "").strip()
            tsummary = str(raw.get("summary") or "").strip()
            if not tid or not tsummary:
                continue
            tool = {
                "id": tid,
                "summary": tsummary,
                "category": str(raw.get("category") or "other").strip(),
                "complexity": int(raw.get("complexity") or 3),
                "must_have": bool(raw.get("must_have", True)),
                "dependencies": [
                    str(d).strip()
                    for d in raw.get("dependencies", [])
                    if str(d).strip()
                ],
            }
            cleaned.append(tool)

        print(f"[OpportunityToolTaggerPersona] Inferred {len(cleaned)} tools")
        return cleaned

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev is None:
                continue
            if ev.kind != "analyze_opportunity_tools":
                continue
            payload = ev.payload or {}
            opp = payload.get("opportunity") or {}
            opp_id = opp.get("id") or payload.get("opportunity_id")
            tools = self._infer_tools(opp)
            self._pending_results.append(
                {
                    "opportunity_id": opp_id,
                    "tools": tools,
                }
            )
        if self._pending_results:
            print(f"[OpportunityToolTaggerPersona] Queued tool_requirements for {len(self._pending_results)} opportunities")

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for result in self._pending_results:
            msgs.append(
                AgentMessage(
                    kind="tool_requirements",
                    payload=result,
                    source=self.persona_id,
                    target="market_opportunity_analyst",
                )
            )
        if msgs:
            print(f"[OpportunityToolTaggerPersona] Emitting {len(msgs)} tool_requirements messages")
        self._pending_results = []
        self._pending_requests = []
        return msgs


class MarketOpportunityAnalystPersona(AgentPersona):
    """Persona that prioritizes opportunities and attaches tool requirements.

    This persona consumes `market_opportunity` messages (typically from
    MarketLandscapeMinerPersona), calls OpportunityToolTaggerPersona to label the
    required tools for each opportunity, and then assigns a priority score and
    rationale. Results are written to `runs/market_opportunities_analyzed.jsonl`
    and emitted as `market_opportunity_analysis` messages.
    """

    def __init__(self, persona_id: str = "market_opportunity_analyst") -> None:
        super().__init__(persona_id)
        self._pending_opportunities: List[Dict[str, Any]] = []
        self._tool_tagger = OpportunityToolTaggerPersona()

    def _score_opportunity(
        self, opportunity: Dict[str, Any], tools: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        summary = str(opportunity.get("summary") or "").strip()
        job = str(opportunity.get("job_to_be_done") or "").strip()
        delivery_mode = str(opportunity.get("delivery_mode") or "").strip()

        tool_lines = []
        for t in tools[:8]:
            tool_lines.append(
                f"- {t.get('id')}: {t.get('summary')} "
                f"(category={t.get('category')}, complexity={t.get('complexity')})"
            )

        lines: List[str] = [
            "You are helping an autonomous digital agent company prioritize market opportunities.",
            "Each opportunity has already been judged to be aligned and promising, but",
            "you should still differentiate them by estimated impact and feasibility.",
            "",
            "Consider:",
            "- How clear and painful the underlying job-to-be-done is.",
            "- How likely buyers are to pay for this as a recurring service.",
            "- How amenable the work is to automation by software agents.",
            "- Whether the required tools look tractable versus extremely bespoke.",
            "",
            "Opportunity:",
            f"- Summary: {summary}",
            f"- Job to be done: {job or '(not specified)'}",
            f"- Delivery mode: {delivery_mode or '(not specified)'}",
            "",
            "Required tools (proposed by a separate tool-tagger persona):",
        ]
        lines.extend(tool_lines or ["- (no tools listed)"])

        message = "\n".join(lines)

        schema_dir = ROOT / "schemas" / "io"
        schema_path = schema_dir / "market_opportunity_priority.json"

        print(f"[MarketOpportunityAnalystPersona] Scoring opportunity '{summary}'...")
        try:
            parsed = hydrate_schema(schema_path, message)
        except Exception as exc:
            print(f"[MarketOpportunityAnalystPersona] ERROR during hydrate_schema: {exc}")
            return {"priority_score": 0.5, "rationale": "fallback: hydration failed"}

        score_raw = parsed.get("priority_score", 0.5)
        try:
            score = float(score_raw)
        except (TypeError, ValueError):
            score = 0.5

        score = max(0.0, min(1.0, score))
        rationale = str(parsed.get("rationale") or "").strip() or "no rationale provided"
        return {"priority_score": score, "rationale": rationale}

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev is None:
                continue
            if ev.kind != "market_opportunity":
                continue
            payload = ev.payload or {}
            self._pending_opportunities.append(payload)

    def dictate(self) -> List[AgentMessage]:
        if not self._pending_opportunities:
            return []

        runs_dir = ROOT / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        analyzed_path = runs_dir / "market_opportunities_analyzed.jsonl"

        # Build an index of existing analyses to avoid re-processing opportunities
        # that already have non-empty tool tags. Entries with empty or missing
        # tools are treated as cache misses and will be re-analyzed.
        existing_records = _iter_jsonl(analyzed_path)
        existing_good: Dict[str, bool] = {}
        for rec in existing_records:
            oid = rec.get("opportunity_id")
            if not isinstance(oid, str) or not oid:
                continue
            tools = rec.get("tools") or []
            if tools:
                existing_good[oid] = True
            else:
                existing_good.setdefault(oid, False)

        outgoing: List[AgentMessage] = []

        with analyzed_path.open("a", encoding="utf-8") as f:
            for opp in self._pending_opportunities:
                opp_id = opp.get("id")
                if not isinstance(opp_id, str) or not opp_id:
                    continue

                if existing_good.get(opp_id):
                    print(f"[MarketOpportunityAnalystPersona] Skipping already-analyzed opportunity id={opp_id} with existing tool tags")
                    continue

                tool_msg = AgentMessage(
                    kind="analyze_opportunity_tools",
                    payload={"opportunity_id": opp_id, "opportunity": opp},
                    source=self.persona_id,
                    target="opportunity_tool_tagger",
                )
                tool_results = self._tool_tagger.tick(tool_msg)
                tools: List[Dict[str, Any]] = []
                for m in tool_results:
                    if m.kind == "tool_requirements":
                        payload = m.payload or {}
                        if payload.get("opportunity_id") == opp_id:
                            tools = list(payload.get("tools") or [])
                            break

                score_info = self._score_opportunity(opp, tools)

                record = {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "opportunity_id": opp_id,
                    "summary": opp.get("summary"),
                    "target_customer": opp.get("target_customer"),
                    "job_to_be_done": opp.get("job_to_be_done"),
                    "delivery_mode": opp.get("delivery_mode"),
                    "evidence_urls": opp.get("evidence_urls", []),
                    "priority_score": score_info["priority_score"],
                    "priority_rationale": score_info["rationale"],
                    "tools": tools,
                }
                f.write(json.dumps(record) + "\n")

                outgoing.append(
                    AgentMessage(
                        kind="market_opportunity_analysis",
                        payload=record,
                        source=self.persona_id,
                        target="overseer",
                    )
                )

        print(f"[MarketOpportunityAnalystPersona] Analyzed {len(self._pending_opportunities)} opportunities; emitted {len(outgoing)} analyses")
        self._pending_opportunities = []
        return outgoing


class CapabilityRDPersona(AgentPersona):
    """R&D persona focused on capability performance and improvement.

    On a 'start_research_session' message, it inspects historical stats and
    existing tool-discovery logs to propose opportunities for improving or
    augmenting capabilities. Results are emitted as 'rnd_opportunity' messages
    targeted at the overseer.
    """

    def __init__(self, persona_id: str = "capability_rnd") -> None:
        super().__init__(persona_id)
        self._pending_opportunities: List[Dict[str, Any]] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "start_research_session":
                continue

            raw_session_id = ev.payload.get("session_id")
            session_id = str(raw_session_id or datetime.now(timezone.utc).isoformat())
            focus = ev.payload.get("focus", "capabilities")

            improvements = suggest_capability_improvements()
            rev_snapshot = compute_revenue_snapshot()
            ranked_stats = {s["capability_id"]: s for s in improvements.get("ranked_stats", [])}
            underperforming = list(improvements.get("underperforming", []))

            # Group any existing tool discovery suggestions by capability_id.
            tool_discovery_path = ROOT / "runs" / "tool_discovery.jsonl"
            tool_records = _iter_jsonl(tool_discovery_path)
            tools_by_cap: Dict[str, List[Dict[str, Any]]] = {}
            for rec in tool_records:
                cap_id = rec.get("capability_id")
                if not cap_id:
                    continue
                tools_by_cap.setdefault(cap_id, []).append(
                    {
                        "tool_id": rec.get("tool_id"),
                        "tool_name": rec.get("tool_name"),
                        "score": rec.get("score"),
                    }
                )

            opportunities: List[Dict[str, Any]] = []
            for cap_id in underperforming:
                stats = ranked_stats.get(cap_id, {})
                tool_suggestions = tools_by_cap.get(cap_id, [])

                opp = {
                    "session_id": session_id,
                    "focus": focus,
                    "capability_id": cap_id,
                    "stats": stats,
                    "tool_suggestions": tool_suggestions,
                    "revenue_snapshot": {
                        "total_amount": rev_snapshot.total_amount,
                        "currency": rev_snapshot.currency,
                        "payment_events": rev_snapshot.count,
                    },
                }
                opportunities.append(opp)

            self._pending_opportunities.extend(opportunities)

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for opp in self._pending_opportunities:
            msgs.append(
                AgentMessage(
                    kind="rnd_opportunity",
                    payload=opp,
                    source=self.persona_id,
                    target="overseer",
                )
            )
        self._pending_opportunities.clear()
        return msgs


class OverseerPersona(AgentPersona):
    """Overseer persona that coordinates R&D sessions.

    It receives high-level commands (e.g. 'start_research_session'), triggers
    internal R&D personas such as 'capability_rnd', and aggregates their
    findings into messages suitable for external callers.
    """

    def __init__(self, persona_id: str = "overseer") -> None:
        super().__init__(persona_id)
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._outbox: List[AgentMessage] = []

    def _start_capability_research(self, session_id: str, focus: str, origin: Optional[str]) -> None:
        """Synchronously trigger a capability R&D tick and collect its results.

        This also optionally kicks off a web research pass (via 'web_research')
        so that sessions can be enriched with fresh external context.
        """

        rnd = get_persona("capability_rnd")
        if rnd is not None:
            start_msg = AgentMessage(
                kind="start_research_session",
                payload={"session_id": session_id, "focus": focus},
                source=self.persona_id,
                target="capability_rnd",
            )
            outgoing = rnd.tick(start_msg)

            for msg in outgoing:
                if msg.target == self.persona_id and msg.kind == "rnd_opportunity":
                    # Store per-session summary for internal bookkeeping.
                    sess = self._sessions.setdefault(session_id, {"origin": origin, "opportunities": []})
                    sess["opportunities"].append(msg.payload)

                    # Forward a copy of the opportunity back to the original requester, if any.
                    self._outbox.append(
                        AgentMessage(
                            kind="rnd_opportunity",
                            payload=msg.payload,
                            source=self.persona_id,
                            target=origin,
                        )
                    )

        # Optionally enrich the session with a web_research pass.
        web_research = get_persona("web_research")
        if web_research is not None and focus:
            query = f"latest tools, methods, and market context for improving {focus} capabilities"
            wr_msg = AgentMessage(
                kind="web_research",
                payload={"query": query, "max_results": 3},
                source=self.persona_id,
                target="web_research",
            )
            wr_outgoing = web_research.tick(wr_msg)
            for msg in wr_outgoing:
                if msg.kind == "web_research_results":
                    sess = self._sessions.setdefault(
                        session_id,
                        {"origin": origin, "opportunities": [], "web_research": []},
                    )
                    sess.setdefault("web_research", []).append(msg.payload)

                    # Forward a copy to the original requester as well.
                    self._outbox.append(
                        AgentMessage(
                            kind="web_research_results",
                            payload=msg.payload,
                            source=self.persona_id,
                            target=origin,
                        )
                    )

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind == "start_research_session":
                raw_session_id = ev.payload.get("session_id")
                session_id = str(raw_session_id or datetime.now(timezone.utc).isoformat())
                focus = ev.payload.get("focus", "capabilities")

                if session_id not in self._sessions:
                    self._sessions[session_id] = {
                        "origin": ev.source,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "focus": focus,
                        "opportunities": [],
                    }

                self._start_capability_research(session_id, focus, ev.source)

            elif ev.kind == "rnd_opportunity":
                # In case external callers route capability_rnd results directly here.
                session_id = str(ev.payload.get("session_id", "unknown"))
                sess = self._sessions.setdefault(
                    session_id,
                    {
                        "origin": ev.source,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "focus": ev.payload.get("focus", "capabilities"),
                        "opportunities": [],
                    },
                )
                sess["opportunities"].append(ev.payload)

    def dictate(self) -> List[AgentMessage]:
        outgoing = list(self._outbox)
        self._outbox.clear()
        return outgoing


class WebSearchPersona(AgentPersona):
    """Persona that performs web searches via SearxNG.

    Expected incoming message:
      kind="web_search", payload={"query": str, "max_results": int?}

    It responds with a single message:
      kind="web_search_results", payload={"query": str, "results": [...]}.
    """

    def __init__(self, persona_id: str = "web_search") -> None:
        super().__init__(persona_id)
        self._pending_requests: List[Dict[str, Any]] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "web_search":
                continue
            payload = ev.payload or {}
            query = str(payload.get("query", "")).strip()
            if not query:
                continue
            max_results_val = payload.get("max_results")
            try:
                max_results = int(max_results_val) if max_results_val is not None else 5
            except (TypeError, ValueError):
                max_results = 5
            self._pending_requests.append(
                {
                    "query": query,
                    "max_results": max_results,
                    "origin": ev.source,
                }
            )

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending_requests:
            results = searxng_search(
                query=req["query"],
                max_results=req["max_results"],
            )
            msgs.append(
                AgentMessage(
                    kind="web_search_results",
                    payload={
                        "query": req["query"],
                        "results": results,
                    },
                    source=self.persona_id,
                    target=req["origin"],
                )
            )
        self._pending_requests.clear()
        return msgs


class WikidataSparqlPersona(AgentPersona):
    """Persona that runs SPARQL queries against the local Wikidata endpoint.

    Expected incoming message:
      kind="wikidata_sparql",
      payload={"query": str, "mode"?: "raw" | "rows"}

    It responds with:
      kind="wikidata_sparql_results",
      payload={
        "success": bool,
        "query": str,
        "mode": str,
        "head": {...}?,        # from SPARQL JSON
        "bindings": [...]{},   # from SPARQL JSON
        "rows": [...]{},       # simplified table [{var: value, ...}]
        "error": str?,
      }
    """

    def __init__(self, persona_id: str = "wikidata_sparql") -> None:
        super().__init__(persona_id)
        self._pending_requests: List[Dict[str, Any]] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "wikidata_sparql":
                continue
            payload = ev.payload or {}
            query = str(payload.get("query", "")).strip()
            if not query:
                continue
            mode = str(payload.get("mode", "rows")).strip().lower()
            if mode not in ("raw", "rows"):
                mode = "rows"
            self._pending_requests.append(
                {
                    "origin": ev.source,
                    "query": query,
                    "mode": mode,
                }
            )

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending_requests:
            origin = req["origin"]
            query = req["query"]
            mode = req["mode"]
            try:
                data = wikidata_sparql(query)
                head = data.get("head", {})
                vars_ = head.get("vars", []) or []
                bindings = data.get("results", {}).get("bindings", []) or []

                rows: List[Dict[str, Any]] = []
                for b in bindings:
                    row: Dict[str, Any] = {}
                    for v in vars_:
                        cell = b.get(v)
                        if isinstance(cell, dict):
                            # Prefer the "value" field; callers can fall back to raw
                            row[v] = cell.get("value")
                        else:
                            row[v] = None
                    rows.append(row)

                payload: Dict[str, Any] = {
                    "success": True,
                    "query": query,
                    "mode": mode,
                }
                if mode in ("raw",):
                    payload["head"] = head
                    payload["bindings"] = bindings
                # Always include simplified rows for convenience.
                payload["rows"] = rows
            except Exception as exc:
                payload = {
                    "success": False,
                    "query": query,
                    "mode": mode,
                    "error": str(exc),
                }

            msgs.append(
                AgentMessage(
                    kind="wikidata_sparql_results",
                    payload=payload,
                    source=self.persona_id,
                    target=origin,
                )
            )

        self._pending_requests.clear()
        return msgs

class ArxivBrowserPersona(AgentPersona):
    """Persona that uses Playwright to browse arXiv and fetch abstracts.

    Initial, deliberately narrow surface area:
      - Incoming:
          kind=\"fetch_arxiv_cs_ai_top_abstract\", payload={}
      - Outgoing:
          kind=\"arxiv_abstract\", payload={\"title\", \"url\", \"abstract\"}
    """

    def __init__(self, persona_id: str = "arxiv_browser") -> None:
        super().__init__(persona_id)
        self._pending_requests: List[Dict[str, Any]] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "fetch_arxiv_cs_ai_top_abstract":
                continue
            # No additional payload required for now, but we keep origin.
            self._pending_requests.append({"origin": ev.source})

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending_requests:
            try:
                result = fetch_top_cs_ai_abstract_sync()
                payload: Dict[str, Any] = {
                    "success": True,
                    "title": result.get("title"),
                    "url": result.get("url"),
                    "abstract": result.get("abstract"),
                }
            except Exception as e:
                payload = {
                    "success": False,
                    "error": str(e),
                }

            msgs.append(
                AgentMessage(
                    kind="arxiv_abstract",
                    payload=payload,
                    source=self.persona_id,
                    target=req["origin"],
                )
            )

        self._pending_requests.clear()
        return msgs


class WebResearchPersona(AgentPersona):
    """Persona that combines SearxNG search + Playwright browsing for research.

    Expected incoming message:
      kind="web_research", payload={"query": str, "max_results": int?}

    It responds with:
      kind="web_research_results",
      payload={
        "success": bool,
        "query": str,
        "search_results": [...],
        "top_page": {"url": str, "content": str?}?,
      }
    """

    def __init__(self, persona_id: str = "web_research") -> None:
        super().__init__(persona_id)
        self._pending_requests: List[Dict[str, Any]] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "web_research":
                continue
            payload = ev.payload or {}
            query = str(payload.get("query", "")).strip()
            if not query:
                continue
            max_results_val = payload.get("max_results")
            try:
                max_results = int(max_results_val) if max_results_val is not None else 5
            except (TypeError, ValueError):
                max_results = 5
            self._pending_requests.append(
                {
                    "query": query,
                    "max_results": max_results,
                    "origin": ev.source,
                }
            )

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending_requests:
            query = req["query"]
            max_results = req["max_results"]
            origin = req["origin"]

            try:
                backend = os.environ.get("WEB_RESEARCH_BACKEND", "searxng").strip().lower()
                print(f"[web_research] query={query!r} max_results={max_results} backend={backend}")

                if backend == "brightdata":
                    search_results = brightdata_serp_search(query=query, max_results=max_results)
                else:
                    search_results = searxng_search(query=query, max_results=max_results)

                top_page_info: Dict[str, Any] = {}

                if not search_results:
                    # Help distinguish genuine "no hits" from backend failures. The
                    # SearxNG helper now logs connectivity / JSON errors; this
                    # warning is primarily for long-running loops so users can
                    # notice that searches are silently returning nothing.
                    print(
                        "[web_research] WARNING: search backend returned 0 results. "
                        "If this persists across diverse queries, check that the "
                        "SearxNG/Bright Data configuration and environment variables "
                        "are set correctly."
                    )
                else:
                    top = search_results[0]
                    url = top.get("url") or ""
                    if url:
                        print(f"[web_research] fetching top URL={url!r}")

                        # 1) Try free Firecrawl markdown (if configured).
                        content = firecrawl_fetch_markdown(url) or ""

                        # 2) If Firecrawl not configured or fails, fall back to Playwright.
                        if not content:
                            print("[web_research] Firecrawl failed or unavailable; falling back to Playwright.")
                            steps = [
                                {
                                    "tool": "navigate",
                                    "input": {"url": url, "wait_for": "load"},
                                },
                                {
                                    "tool": "get_page_content",
                                    "input": {"selector": "body", "max_length": 4000},
                                },
                            ]
                            step_results = execute_playwright_steps_sync(steps)
                            if len(step_results) >= 2:
                                content = step_results[1].get("result", {}).get("content", "") or ""

                        # 3) If both free options fail, optionally fall back to Bright Data Unlocker.
                        if not content and os.environ.get("BRIGHTDATA_UNLOCKER_ZONE"):
                            print("[web_research] Playwright/Firecrawl empty; falling back to Bright Data Web Unlocker.")
                            md = brightdata_unblock_markdown(url)
                            if md:
                                content = md

                        top_page_info = {"url": url, "content": content}

                payload: Dict[str, Any] = {
                    "success": True,
                    "query": query,
                    "search_results": search_results,
                }
                if top_page_info:
                    payload["top_page"] = top_page_info
            except Exception as e:
                print(f"[web_research] ERROR during research: {e}")
                payload = {"success": False, "query": query, "error": str(e)}

            msgs.append(
                AgentMessage(
                    kind="web_research_results",
                    payload=payload,
                    source=self.persona_id,
                    target=origin,
                )
            )

        self._pending_requests.clear()
        return msgs


class BrowserPersona(AgentPersona):
    """Generic browser persona backed by Playwright tools.

    Expected incoming message:
      kind=\"browser_steps\",
      payload={\"steps\": [{\"tool\": str, \"input\": dict}, ...]}

    It responds with:
      kind=\"browser_results\",
      payload={\"steps\": [...results...], \"tools\": PLAYWRIGHT_TOOLS}
    """

    def __init__(self, persona_id: str = "browser") -> None:
        super().__init__(persona_id)
        self._pending_steps: List[Dict[str, Any]] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "browser_steps":
                continue
            steps = ev.payload.get("steps", [])
            if not isinstance(steps, list):
                continue
            self._pending_steps.append(
                {
                    "origin": ev.source,
                    "steps": steps,
                }
            )

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending_steps:
            origin = req["origin"]
            steps = req["steps"]
            try:
                results = execute_playwright_steps_sync(steps)
                payload: Dict[str, Any] = {
                    "success": True,
                    "steps": results,
                    "tools": PLAYWRIGHT_TOOLS,
                }
            except Exception as e:
                payload = {
                    "success": False,
                    "error": str(e),
                    "tools": PLAYWRIGHT_TOOLS,
                }

            msgs.append(
                AgentMessage(
                    kind="browser_results",
                    payload=payload,
                    source=self.persona_id,
                    target=origin,
                )
            )

        self._pending_steps.clear()
        return msgs


class EchoPersona(AgentPersona):
    """Minimal example persona that echoes incoming messages back to the caller.

    This is primarily to validate the spectate/mutate/dictate wiring and the
    HTTP integration; richer R&D personas can be layered on top of the same
    abstraction.
    """

    def __init__(self, persona_id: str = "echo") -> None:
        super().__init__(persona_id)
        self._last_events: List[AgentMessage] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        self._last_events = events

    def dictate(self) -> List[AgentMessage]:
        # Echo the last observed events back out unchanged.
        return list(self._last_events)


class MemoryDemoPersona(AgentPersona):
    """Demo persona that exercises a per-agent vector memory (Phase 13.2).

    Incoming messages:
      - kind="remember", payload={"text": str, ...metadata}
      - kind="recall",   payload={"query": str, "top_k"?: int}

    Behaviour:
      - `remember` writes to a VectorMemoryStore in mutate().
      - `recall` performs a similarity search in mutate() and caches results.
      - dictate() only reads the cached results and emits `memory_recall_results`.
    """

    def __init__(self, persona_id: str = "memory_demo") -> None:
        super().__init__(persona_id)
        self._store = VectorMemoryStore(persona_id)
        self._pending_recalls: List[Dict[str, Any]] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind == "remember":
                text = str(ev.payload.get("text", "")).strip()
                if not text:
                    continue
                meta = dict(ev.payload)
                meta.pop("text", None)
                self._store.add(text=text, metadata=meta)

            elif ev.kind == "recall":
                query = str(ev.payload.get("query", "")).strip()
                if not query:
                    continue
                top_k_val = ev.payload.get("top_k")
                try:
                    top_k = int(top_k_val) if top_k_val is not None else 5
                except (TypeError, ValueError):
                    top_k = 5
                results = self._store.search(query, top_k=top_k)
                self._pending_recalls.append(
                    {
                        "origin": ev.source,
                        "query": query,
                        "results": results,
                    }
                )

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending_recalls:
            msgs.append(
                AgentMessage(
                    kind="memory_recall_results",
                    payload={
                        "query": req["query"],
                        "results": req["results"],
                    },
                    source=self.persona_id,
                    target=req["origin"],
                )
            )
        self._pending_recalls.clear()
        return msgs


class FormalReasoningPersona(AgentPersona):
    """Persona that exposes the FormalReasoner via AgentMessage.

    This is intended as the primary "agentic" integration point for the
    rdflib-backed formal KB (e.g., KBpedia N3). It wraps a single
    long-lived FormalReasoner instance and provides a small, strictly
    JSON-shaped surface area suitable for LLM tool-calling or other
    agents.

    Incoming messages:
      kind="formal_query", payload={
        "op": "is_a" | "ancestors" | "descendants" | "entails",
        # is_a
        "entity": str,
        "class": str,
        # ancestors/descendants
        #   use "class": str,
        # entails
        "subject": str,
        "predicate": str,
        "object": str,
      }

    Outgoing messages (one per incoming query):
      kind="formal_result", payload={
        "success": bool,
        "op": str,
        "query": {...original payload...},
        "result": Any,   # bool | list[str]
        "error": str?,   # present when success is False
      }

    If the FormalReasoner fails to initialize, the persona still
    responds, but marks all queries as unsuccessful and returns a
    best-effort error string.
    """

    def __init__(self, persona_id: str = "formal_reasoner") -> None:
        super().__init__(persona_id)
        self._pending_requests: List[Dict[str, Any]] = []
        self._init_error: Optional[str] = None

        try:
            self._reasoner = FormalReasoner()
        except FormalReasonerError as exc:
            # Defer failures to runtime responses so callers get a
            # structured error instead of crashing the whole agent loop.
            self._reasoner = None
            self._init_error = str(exc)

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "formal_query":
                continue
            payload = ev.payload or {}
            self._pending_requests.append(
                {
                    "origin": ev.source,
                    "payload": payload,
                }
            )

    def _handle_single(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a single formal query against the underlying reasoner."""

        op = str(payload.get("op") or "").strip()
        if not op:
            return {
                "success": False,
                "op": op,
                "query": payload,
                "result": None,
                "error": "Missing 'op' in formal_query payload",
            }

        if self._reasoner is None:
            return {
                "success": False,
                "op": op,
                "query": payload,
                "result": None,
                "error": self._init_error or "FormalReasoner failed to initialize",
            }

        try:
            if op == "is_a":
                entity = str(payload.get("entity", "")).strip()
                cls = str(payload.get("class", "")).strip()
                if not entity or not cls:
                    raise ValueError("is_a requires 'entity' and 'class' fields")
                result = self._reasoner.is_a(entity, cls)
            elif op == "ancestors":
                cls = str(payload.get("class", "")).strip()
                if not cls:
                    raise ValueError("ancestors requires 'class' field")
                result = self._reasoner.ancestors(cls)
            elif op == "descendants":
                cls = str(payload.get("class", "")).strip()
                if not cls:
                    raise ValueError("descendants requires 'class' field")
                result = self._reasoner.descendants(cls)
            elif op == "entails":
                subject = str(payload.get("subject", "")).strip()
                predicate = str(payload.get("predicate", "")).strip()
                obj = str(payload.get("object", "")).strip()
                if not subject or not predicate or not obj:
                    raise ValueError("entails requires 'subject', 'predicate', and 'object' fields")
                result = self._reasoner.entails(subject, predicate, obj)
            else:
                raise ValueError(f"Unknown formal op: {op!r}")

            return {
                "success": True,
                "op": op,
                "query": payload,
                "result": result,
            }
        except Exception as exc:
            return {
                "success": False,
                "op": op,
                "query": payload,
                "result": None,
                "error": str(exc),
            }

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending_requests:
            origin = req.get("origin")
            payload = req.get("payload", {})
            result = self._handle_single(payload)

            msgs.append(
                AgentMessage(
                    kind="formal_result",
                    payload=result,
                    source=self.persona_id,
                    target=origin,
                )
            )

        self._pending_requests.clear()
        return msgs


class AiderCodegenPersona(AgentPersona):
    """Persona that wraps the `aider` CLI for code generation.

    Expected incoming messages:
    - kind = "coding_challenge" with payload:
        {
          "challenge": { .. MacgtCodingChallenge dict .. },
          "instructions": str?,          # optional extra guidance
        }
    - kind = "codegen_request" with payload:
        {
          "prompt": str,                 # raw markdown prompt for aider
        }

    Outgoing messages:
    - kind = "codegen_result" with payload:
        {
          "success": bool,
          "model": str,
          "raw_output": str,             # combined stdout/stderr from aider
          "challenge": dict?,            # echoed when available
          "request_kind": str,
        }
    """

    def __init__(self, persona_id: str = "aider_codegen", model: str | None = None) -> None:
        super().__init__(persona_id)
        self._model = model or "openrouter/meta-llama/llama-3.3-70b-instruct:free"
        self._pending: List[AgentMessage] = []

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind not in ("coding_challenge", "codegen_request"):
                continue
            self._pending.append(ev)

    def _call_aider(self, message_md: str, timeout: int = 900) -> Dict[str, Any]:
        """Invoke the aider CLI with a standalone message file.

        We treat aider as a JSON-agnostic code generator here: its full
        textual output is returned to callers, who can parse code blocks
        or diffs as needed.
        """
        import subprocess
        import tempfile
        import shutil

        env = os.environ.copy()
        if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
            env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
        env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")

        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write(message_md)
            msg_path = f.name

        cmd = [
            "aider",
            "--no-pretty",
            "--no-stream",
            "--yes-always",
            "--no-git",
            "--edit-format",
            "whole",
            "--model",
            self._model,
            "--message-file",
            msg_path,
        ]

        if shutil.which("aider") is None:
            return {
                "rc": 127,
                "stdout": "",
                "stderr": "aider CLI not found on PATH",
            }

        try:
            p = subprocess.run(
                cmd,
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
            return {
                "rc": p.returncode,
                "stdout": p.stdout or "",
                "stderr": p.stderr or "",
            }
        except subprocess.TimeoutExpired:
            return {
                "rc": 124,
                "stdout": "",
                "stderr": "aider timeout",
            }
        except Exception as exc:
            return {
                "rc": 1,
                "stdout": "",
                "stderr": f"aider invocation error: {exc}",
            }

    def _build_prompt_for_challenge(self, challenge: Dict[str, Any], extra_instructions: str | None) -> str:
        """Render a markdown prompt describing the coding challenge."""
        title = str(challenge.get("title", "Untitled Challenge"))
        desc = str(challenge.get("description", ""))
        difficulty = str(challenge.get("difficulty", ""))
        target_fn = str(challenge.get("target_function", "solve"))
        input_desc = str(challenge.get("input_description", ""))
        output_desc = str(challenge.get("output_description", ""))
        tests = challenge.get("tests") or []

        lines: List[str] = []
        lines.append(f"# Coding Challenge: {title}")
        if difficulty:
            lines.append(f"- Difficulty: **{difficulty}**")
        lines.append("")
        if desc:
            lines.append("## Problem Description")
            lines.append(desc)
            lines.append("")
        lines.append("## Function Contract")
        lines.append(
            f"Implement a Python function named `{target_fn}(input_data)` that:\n"
            f"- Expects input shaped as: {input_desc or '(see tests)'}\n"
            f"- Must return output shaped as: {output_desc or '(see tests)'}\n"
        )
        lines.append("")
        if tests:
            lines.append("## Example Tests (pseudocode)")
            for t in tests:
                t_id = t.get("id")
                t_desc = t.get("description") or ""
                inp = json.dumps(t.get("input"), ensure_ascii=False)
                out = json.dumps(t.get("expected_output"), ensure_ascii=False)
                lines.append(f"- Test `{t_id}`: {t_desc}")
                lines.append(f"  - Input: `{inp}`")
                lines.append(f"  - Expected output: `{out}`")
            lines.append("")

        lines.append("## Requirements")
        lines.append(
            "- Write clean, idiomatic Python 3.\n"
            "- Do not import non-standard libraries.\n"
            "- Prefer a single top-level function named exactly as specified.\n"
            "- Include minimal docstrings or comments where helpful."
        )
        if extra_instructions:
            lines.append("")
            lines.append("## Additional Instructions")
            lines.append(extra_instructions)

        return "\n".join(lines)

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending:
            challenge = None
            prompt_text = None

            if req.kind == "coding_challenge":
                payload = req.payload or {}
                challenge = payload.get("challenge") or {}
                extra = payload.get("instructions") or ""
                prompt_text = self._build_prompt_for_challenge(challenge, extra_instructions=extra)
            elif req.kind == "codegen_request":
                prompt_text = str(req.payload.get("prompt", ""))

            if not prompt_text:
                result_payload = {
                    "success": False,
                    "model": self._model,
                    "raw_output": "",
                    "challenge": challenge,
                    "request_kind": req.kind,
                    "error": "Empty prompt for aider codegen",
                }
            else:
                call_result = self._call_aider(prompt_text)
                rc = int(call_result.get("rc", 1))
                stdout = str(call_result.get("stdout", ""))
                stderr = str(call_result.get("stderr", ""))
                result_payload = {
                    "success": rc == 0,
                    "model": self._model,
                    "raw_output": stdout + (("\n" + stderr) if stderr else ""),
                    "challenge": challenge,
                    "request_kind": req.kind,
                }

            msgs.append(
                AgentMessage(
                    kind="codegen_result",
                    payload=result_payload,
                    source=self.persona_id,
                    target=req.source,
                )
            )

        self._pending.clear()
        return msgs


class MacgtTeamPersona(AgentPersona):
    """Persona that runs a MACGT team graph over coding challenges.

    This persona delegates actual code generation to underlying personas
    (e.g., `aider_codegen`) via the `TeamGraphRuntime` defined in
    `macgt_architecture.py`.

    Incoming:
    - kind = "coding_challenge" with payload:
        {
          "challenge": { .. MacgtCodingChallenge dict .. }
        }

    Outgoing:
    - kind = "macgt_run_result" with payload:
        {
          "team_result": { .. TeamRunResult.to_json() .. }
        }
    """

    def __init__(self, persona_id: str = "macgt_team") -> None:
        super().__init__(persona_id)
        self._pending: List[AgentMessage] = []

        # Lazy import to avoid circular import at module load time.
        from macgt_architecture import (
            AgentNodeConfig as _AgentNodeConfig,
            EdgeConfig as _EdgeConfig,
            TeamGraphConfig as _TeamGraphConfig,
            TeamGraphRuntime as _TeamGraphRuntime,
        )

        team_cfg = _TeamGraphConfig(
            id="default_macgt_team",
            agents=[
                _AgentNodeConfig(
                    id="codegen",
                    persona_id="aider_codegen",
                    role="primary-codegen",
                    params={},
                )
            ],
            edges=[],
            metadata={"kind": "single-node", "version": "v0"},
        )
        self._runtime = _TeamGraphRuntime(team_cfg)

    def mutate(self, events: List[AgentMessage]) -> None:
        for ev in events:
            if ev.kind != "coding_challenge":
                continue
            self._pending.append(ev)

    def dictate(self) -> List[AgentMessage]:
        msgs: List[AgentMessage] = []
        for req in self._pending:
            payload = req.payload or {}
            challenge = payload.get("challenge") or {}
            challenge_id = str(challenge.get("challenge_id") or challenge.get("id") or "unknown")

            try:
                team_result = self._runtime.run_once(challenge=challenge, challenge_id=challenge_id)
                result_payload = {
                    "team_result": team_result.to_json(),
                }
            except Exception as exc:
                result_payload = {
                    "team_result": {
                        "team_id": "default_macgt_team",
                        "challenge_id": challenge_id,
                        "success": False,
                        "score": 0.0,
                        "details": {
                            "error": str(exc),
                        },
                    }
                }

            msgs.append(
                AgentMessage(
                    kind="macgt_run_result",
                    payload=result_payload,
                    source=self.persona_id,
                    target=req.source,
                )
            )

        self._pending.clear()
        return msgs


def bootstrap_default_personas() -> None:
    """Register a small set of default personas for immediate use.

    Currently this includes:
    - 'echo': basic echo persona for smoke testing.
    - 'capability_rnd': capability-focused research-and-development persona.
    - 'overseer': coordinator persona that kicks off R&D sessions.
    """

    if "capability_rnd" not in _PERSONAS:
        register_persona(CapabilityRDPersona("capability_rnd"))

    if "overseer" not in _PERSONAS:
        register_persona(OverseerPersona("overseer"))

    if "web_search" not in _PERSONAS:
        register_persona(WebSearchPersona("web_search"))

    if "wikidata_sparql" not in _PERSONAS:
        register_persona(WikidataSparqlPersona("wikidata_sparql"))

    if "browser" not in _PERSONAS:
        register_persona(BrowserPersona("browser"))

    if "arxiv_browser" not in _PERSONAS:
        register_persona(ArxivBrowserPersona("arxiv_browser"))

    if "web_research" not in _PERSONAS:
        register_persona(WebResearchPersona("web_research"))

    if "memory_demo" not in _PERSONAS:
        register_persona(MemoryDemoPersona("memory_demo"))

    if "formal_reasoner" not in _PERSONAS:
        register_persona(FormalReasoningPersona("formal_reasoner"))

    if "echo" not in _PERSONAS:
        register_persona(EchoPersona("echo"))

    if "aider_codegen" not in _PERSONAS:
        register_persona(AiderCodegenPersona("aider_codegen"))

    if "macgt_team" not in _PERSONAS:
        register_persona(MacgtTeamPersona("macgt_team"))

