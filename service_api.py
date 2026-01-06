from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from capabilities import CapabilityRegistry
from evaluation import EvaluationResult, evaluate_best_capability, suggest_capability_improvements
from executor import ExecutionResult, execute
from logging_utils import log_execution, log_evaluation
from revenue_metrics import compute_revenue_snapshot, snapshot_as_dict
from agent_persona import AgentMessage as CoreAgentMessage
from agent_persona import bootstrap_default_personas, get_persona


ROOT = Path(__file__).resolve().parent


class ExecuteRequest(BaseModel):
    capability_id: str
    input: Dict[str, Any]


class ExecutionDTO(BaseModel):
    capability_id: str
    input: Dict[str, Any]
    output: Dict[str, Any]
    effects: List[Dict[str, Any]]


class EvaluationDTO(BaseModel):
    capability_id: str
    technical_success: bool
    business_score: float
    notes: str


class PlanResponse(BaseModel):
    offer_id: Optional[str]
    recommendations: List[Dict[str, Any]]


class ImprovementSuggestionsResponse(BaseModel):
    ranked_stats: List[Dict[str, Any]]
    underperforming: List[str]


class RevenueSnapshotResponse(BaseModel):
    total_amount: float
    currency: str
    count: int
    ts: str


class AgentMessageDTO(BaseModel):
    """HTTP-facing representation of an agent message."""

    kind: str
    payload: Dict[str, Any] = {}
    source: Optional[str] = None
    target: Optional[str] = None


class AgentTickResponse(BaseModel):
    """Response from a single spectate→mutate→dictate tick for a persona."""

    persona_id: str
    messages: List[AgentMessageDTO]


app = FastAPI(title="Autonomous Company Brain API")

# Ensure a minimal set of personas is registered when the service starts up.
bootstrap_default_personas()


@app.get("/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "time": datetime.utcnow().isoformat() + "Z"}


@app.post("/execute-capability", response_model=ExecutionDTO)
def execute_capability(req: ExecuteRequest) -> ExecutionDTO:
    result: ExecutionResult = execute(req.capability_id, req.input)

    record = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "capability_id": result.capability_id,
        "input": result.input,
        "output": result.output,
        "effects": result.effects,
    }
    log_execution(record)

    return ExecutionDTO(**record)


@app.post("/evaluate-offer", response_model=EvaluationDTO)
def evaluate_offer() -> EvaluationDTO:
    ev: EvaluationResult = evaluate_best_capability()

    record = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "capability_id": ev.capability_id,
        "technical_success": ev.technical_success,
        "business_score": ev.business_score,
        "notes": ev.notes,
    }
    log_evaluation(record)

    return EvaluationDTO(**{k: record[k] for k in ("capability_id", "technical_success", "business_score", "notes")})


@app.get("/plan-for-offer", response_model=PlanResponse)
def plan_for_offer() -> PlanResponse:
    # Reuse evaluation scoring logic but without executing.
    from evaluation import _load_json, _score_capability_for_offer  # type: ignore

    offer_schema_path = ROOT / "x41_bkup" / "capitalism" / "schemas" / "offer_spec_schema.json"
    offer_instance_path = ROOT / "business" / "offer_send_invoice_saas.json"

    offer = _load_json(offer_instance_path)
    offer_id = offer.get("offer_id")

    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    registry = CapabilityRegistry.from_index(cap_index)

    scored: List[Dict[str, Any]] = []
    for cap in registry.all():
        s = _score_capability_for_offer(offer, cap.name, cap.tags)
        if s > 0:
            scored.append(
                {
                    "capability_id": cap.capability_id,
                    "name": cap.name,
                    "tags": cap.tags,
                    "score": s,
                    "implementation_kind": cap.implementation.kind,
                }
            )

    scored.sort(key=lambda x: x["score"], reverse=True)

    return PlanResponse(offer_id=offer_id, recommendations=scored)


@app.get("/improvement-suggestions", response_model=ImprovementSuggestionsResponse)
def improvement_suggestions() -> ImprovementSuggestionsResponse:
    """Expose history-based capability improvement suggestions."""
    raw = suggest_capability_improvements()
    return ImprovementSuggestionsResponse(
        ranked_stats=list(raw.get("ranked_stats", [])),
        underperforming=list(raw.get("underperforming", [])),
    )


@app.get("/revenue-metrics", response_model=RevenueSnapshotResponse)
def revenue_metrics() -> RevenueSnapshotResponse:
    """Return a simple snapshot of revenue metrics derived from the local ledger."""
    snap = compute_revenue_snapshot()
    payload = snapshot_as_dict(snap)
    return RevenueSnapshotResponse(**payload)


@app.post("/agents/{persona_id}/message", response_model=AgentTickResponse)
def send_agent_message(persona_id: str, msg: AgentMessageDTO) -> AgentTickResponse:
    """Run a single spectate→mutate→dictate tick for the given persona.

    This is the HTTP entry point for message-driven agents in the system. Each
    request corresponds to a single "Ralph loop" unit of work: one message in,
    optional messages out, with internal state/logs handled by the persona.
    """

    persona = get_persona(persona_id)
    if persona is None:
        raise HTTPException(status_code=404, detail=f"Unknown persona_id {persona_id!r}")

    incoming = CoreAgentMessage(
        kind=msg.kind,
        payload=msg.payload,
        source=msg.source,
        target=msg.target,
    )
    outgoing_core = persona.tick(incoming)

    outgoing_dto = [
        AgentMessageDTO(
            kind=m.kind,
            payload=m.payload,
            source=m.source,
            target=m.target,
        )
        for m in outgoing_core
    ]

    return AgentTickResponse(persona_id=persona.persona_id, messages=outgoing_dto)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("service_api:app", host="0.0.0.0", port=8000, reload=False)

