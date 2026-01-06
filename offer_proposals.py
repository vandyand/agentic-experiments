import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from capabilities import CapabilityRegistry
from company_planner import score_capability_for_offer


ROOT = Path(__file__).resolve().parent


@dataclass
class Proposal:
    offer_id: str
    source_ts: str
    selected_capability_id: str
    candidate_capabilities: List[Tuple[int, str]]
    workflow_path: Optional[str]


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


def _load_registry() -> CapabilityRegistry:
    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")
    return CapabilityRegistry.from_index(cap_index)


def _score_capabilities_for_offer(offer: Dict[str, Any], registry: CapabilityRegistry) -> List[Tuple[int, str]]:
    scored: List[Tuple[int, str]] = []
    for cap in registry.all():
        s = score_capability_for_offer(offer, cap.name, cap.tags)
        if s > 0:
            scored.append((s, cap.capability_id))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored


def _select_workflow_for_offer(offer: Dict[str, Any]) -> Optional[str]:
    """Very simple heuristic: if the offer talks about invoices or reminders, use autobill workflow."""
    blob_fields = [
        offer.get("short_tagline", ""),
        offer.get("detailed_description", ""),
        offer.get("solution_outline", ""),
        " ".join(offer.get("core_pain_points", []) or []),
    ]
    blob = " \n".join(t.lower() for t in blob_fields if isinstance(t, str))

    keywords = ["invoice", "invoices", "billing", "reminder", "reminders", "payment"]
    if any(k in blob for k in keywords):
        wf_path = ROOT / "workflows" / "autobill_workflow.json"
        if wf_path.is_file():
            return str(wf_path.relative_to(ROOT))
    return None


def build_proposal_for_offer_record(rec: Dict[str, Any], registry: CapabilityRegistry) -> Optional[Proposal]:
    if rec.get("status") != "ok":
        return None
    offer = rec.get("offer")
    if not isinstance(offer, dict):
        return None

    scored = _score_capabilities_for_offer(offer, registry)
    if not scored:
        return None

    best_score, best_cap_id = scored[0]
    if best_score <= 0:
        return None

    offer_id = str(offer.get("offer_id", "unknown-offer"))
    source_ts = str(rec.get("ts", ""))
    workflow_path = _select_workflow_for_offer(offer)

    return Proposal(
        offer_id=offer_id,
        source_ts=source_ts,
        selected_capability_id=best_cap_id,
        candidate_capabilities=scored,
        workflow_path=workflow_path,
    )


def propose_for_all_offers() -> int:
    """Read offers.jsonl and write proposal records to runs/proposals.jsonl."""
    offers_path = ROOT / "runs" / "offers.jsonl"
    proposals_path = ROOT / "runs" / "proposals.jsonl"

    registry = _load_registry()
    proposals_written = 0

    for rec in _iter_jsonl(offers_path):
        prop = build_proposal_for_offer_record(rec, registry)
        if not prop:
            continue

        out_rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "status": "proposed",
            "offer_id": prop.offer_id,
            "source_offer_ts": prop.source_ts,
            "selected_capability_id": prop.selected_capability_id,
            "candidate_capabilities": [
                {"score": score, "capability_id": cid} for score, cid in prop.candidate_capabilities
            ],
            "workflow_path": prop.workflow_path,
        }

        proposals_path.parent.mkdir(parents=True, exist_ok=True)
        with proposals_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(out_rec) + "\n")
        proposals_written += 1

    return proposals_written


if __name__ == "__main__":
    count = propose_for_all_offers()
    print(json.dumps({"proposals_written": count}, indent=2))

