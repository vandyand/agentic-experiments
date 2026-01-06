import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

from jsonschema import Draft7Validator

from capabilities import CapabilityRegistry
from executor import execute, ExecutionResult
from history_analysis import CapabilityStats, compute_capability_stats, rank_capabilities_by_performance
from revenue_metrics import compute_revenue_snapshot


ROOT = Path(__file__).resolve().parent


@dataclass
class EvaluationResult:
    capability_id: str
    technical_success: bool
    business_score: float
    notes: str


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _score_capability_for_offer(offer: Dict[str, Any], cap_name: str, cap_tags: List[str]) -> int:
    text_fields = [
        offer.get("short_tagline", ""),
        offer.get("detailed_description", ""),
        offer.get("solution_outline", ""),
        offer.get("product_type", ""),
        " ".join(offer.get("core_pain_points", []) or []),
        " ".join(offer.get("success_metrics", []) or []),
    ]
    blob = " \n".join(t.lower() for t in text_fields if isinstance(t, str))

    score = 0
    name_lower = cap_name.lower()
    tags_lower = [t.lower() for t in cap_tags]

    for tok in name_lower.split():
        if tok and tok in blob:
            score += 2

    for tag in tags_lower:
        if tag and tag in blob:
            score += 3

    return score


def _load_offer() -> Dict[str, Any]:
    offer_schema_path = ROOT / "x41_bkup" / "capitalism" / "schemas" / "offer_spec_schema.json"
    offer_instance_path = ROOT / "business" / "offer_send_invoice_saas.json"

    if not offer_instance_path.is_file():
        raise SystemExit(f"Missing offer instance: {offer_instance_path}")

    offer_schema = _load_json(offer_schema_path)
    offer = _load_json(offer_instance_path)
    Draft7Validator.check_schema(offer_schema)
    Draft7Validator(offer_schema).validate(offer)
    return offer


def _load_registry() -> CapabilityRegistry:
    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")
    return CapabilityRegistry.from_index(cap_index)


def evaluate_best_capability() -> EvaluationResult:
    """Pick the best capability for the offer and execute/evaluate it.

    This version still uses the text-based relevance heuristic but can be
    combined with history-aware ranking in a meta-loop.
    """

    offer = _load_offer()
    registry = _load_registry()
    caps = registry.all()
    if not caps:
        raise SystemExit("No capabilities loaded from index")

    scored: List[Tuple[int, str]] = []
    for cap in caps:
        s = _score_capability_for_offer(offer, cap.name, cap.tags)
        if s > 0:
            scored.append((s, cap.capability_id))

    if not scored:
        raise SystemExit("No capabilities scored as relevant for this offer")

    scored.sort(key=lambda x: x[0], reverse=True)
    max_score = scored[0][0]

    # Prefer python_function implementation when scores tie, so we can execute locally.
    best_cap_id = None
    for score, cap_id in scored:
        cap = registry.get(cap_id)
        if not cap:
            continue
        if best_cap_id is None:
            best_cap_id = cap_id
        if cap.implementation.kind == "python_function" and score == max_score:
            best_cap_id = cap_id
            break

    if best_cap_id is None:
        raise SystemExit("Could not select a best capability")

    cap = registry.get(best_cap_id)
    assert cap is not None

    example_input = {
        "to": "eval@example.com",
        "invoice_id": "EVAL-1",
        "subject": "Evaluation Invoice",
    }

    result: ExecutionResult = execute(best_cap_id, example_input)

    technical_success = bool(result.output.get("status") == "success")
    business_score = max_score / float(max_score or 1)

    # Fold in a very simple revenue signal: if we have any recorded payments,
    # note them in the evaluation so downstream processes can see business impact.
    rev_snapshot = compute_revenue_snapshot()

    notes = (
        f"Executed capability {best_cap_id} for offer {offer.get('offer_id', '(no id)')}; "
        f"status={result.output.get('status')}, message_id={result.output.get('message_id')!r}. "
        f"Revenue snapshot: total_amount={rev_snapshot.total_amount} {rev_snapshot.currency}, "
        f"payment_events={rev_snapshot.count}."
    )

    return EvaluationResult(
        capability_id=best_cap_id,
        technical_success=technical_success,
        business_score=business_score,
        notes=notes,
    )


def suggest_capability_improvements(
    min_executions: int = 1,
) -> Dict[str, Any]:
    """Use history to suggest capability-level improvements.

    Returns a JSON-serializable dict summarizing:
    - ranked_stats: capabilities sorted by performance
    - underperforming: list of low-performing capability_ids
    """
    stats = compute_capability_stats()
    if not stats:
        return {"ranked_stats": [], "underperforming": []}

    ranked = rank_capabilities_by_performance(stats)

    # Underperforming heuristic: at least min_executions and either
    # zero technical successes or avg_business_score < 0.5.
    underperforming: List[str] = []
    for s in ranked:
        if s.executions < min_executions:
            continue
        tech_rate = (s.technical_successes / float(s.executions or 1)) if s.executions > 0 else 0.0
        if s.technical_successes == 0 or s.avg_business_score < 0.5 or tech_rate < 0.5:
            underperforming.append(s.capability_id)

    return {
        "ranked_stats": [
            {
                "capability_id": s.capability_id,
                "executions": s.executions,
                "evals": s.evals,
                "technical_successes": s.technical_successes,
                "avg_business_score": s.avg_business_score,
            }
            for s in ranked
        ],
        "underperforming": underperforming,
    }


if __name__ == "__main__":
    ev = evaluate_best_capability()
    print("EvaluationResult:")
    print(
        json.dumps(
            {
                "capability_id": ev.capability_id,
                "technical_success": ev.technical_success,
                "business_score": ev.business_score,
                "notes": ev.notes,
            },
            indent=2,
        )
    )
    print("\nHistory-based improvement suggestions:")
    suggestions = suggest_capability_improvements()
    print(json.dumps(suggestions, indent=2))

