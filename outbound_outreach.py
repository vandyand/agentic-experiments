import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from executor import execute, ExecutionResult


ROOT = Path(__file__).resolve().parent


@dataclass
class OutreachPlan:
    offer_id: str
    proposal_ts: str
    lead_email: str
    subject: str
    text: str
    html: str
    capability_id: str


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


def _load_offers_index() -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Index offers by (offer_id, ts) for quick lookup from proposals."""
    offers_path = ROOT / "runs" / "offers.jsonl"
    index: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for rec in _iter_jsonl(offers_path):
        offer = rec.get("offer")
        if not isinstance(offer, dict):
            continue
        offer_id = str(offer.get("offer_id", "unknown-offer"))
        ts = str(rec.get("ts", ""))
        index[(offer_id, ts)] = rec
    return index


def _build_outreach_plan(
    proposal: Dict[str, Any], offers_index: Dict[Tuple[str, str], Dict[str, Any]]
) -> Optional[OutreachPlan]:
    offer_id = str(proposal.get("offer_id", "unknown-offer"))
    source_ts = str(proposal.get("source_offer_ts", ""))
    key = (offer_id, source_ts)
    offer_rec = offers_index.get(key)
    if not offer_rec:
        return None

    offer = offer_rec.get("offer") or {}
    email_meta = offer_rec.get("email") or {}

    lead_email = email_meta.get("from") or ""
    if not lead_email:
        return None

    capability_id = str(proposal.get("selected_capability_id", "send-invoice-email-python"))

    offer_name = offer.get("name", "AutoBill Reminders")
    tagline = offer.get("short_tagline", "")

    subject = f"Idea to automate your invoice reminders ({offer_name})"

    text_lines = [
        "Hi,",
        "",
        "I noticed you work with invoices and billing workflows. I’m building an autonomous system",
        "that automates invoice emails and payment reminders (similar to what your recent emails describe).",
        "",
        f"Concept: {offer_name}",
        f"Why it might help: {tagline}",
        "",
        "If you’re interested in a quick look or lightweight pilot, just reply here and I can share a short demo.",
        "",
        "Best,",
        "AutoBill Agent",
    ]
    text = "\n".join(text_lines)

    html = (
        "<p>Hi,</p>"
        "<p>I noticed you work with invoices and billing workflows. I'm building an autonomous system "
        "that automates invoice emails and payment reminders (similar to what your recent emails describe).</p>"
        f"<p><strong>Concept:</strong> {offer_name}<br>"
        f"<strong>Why it might help:</strong> {tagline}</p>"
        "<p>If you’re interested in a quick look or lightweight pilot, just reply here and I can share a short demo.</p>"
        "<p>Best,<br>AutoBill Agent</p>"
    )

    return OutreachPlan(
        offer_id=offer_id,
        proposal_ts=str(proposal.get("ts", "")),
        lead_email=lead_email,
        subject=subject,
        text=text,
        html=html,
        capability_id=capability_id or "send-invoice-email-python",
    )


def run_outbound_outreach(max_sends: int = 1, dry_run: bool = True) -> int:
    """Send (or simulate) outbound outreach emails for proposals.

    For safety, dry_run defaults to True: we log what we *would* send without
    invoking the email capability. Set dry_run=False to actually send.
    """
    proposals_path = ROOT / "runs" / "proposals.jsonl"
    outreach_log_path = ROOT / "runs" / "outreach.jsonl"

    offers_index = _load_offers_index()
    sent = 0

    for proposal in _iter_jsonl(proposals_path):
        if sent >= max_sends:
            break

        if proposal.get("status") != "proposed":
            continue

        plan = _build_outreach_plan(proposal, offers_index)
        if not plan:
            continue

        # Build input for the email capability (reuse send-invoice-email-python).
        input_data: Dict[str, Any] = {
            "to": plan.lead_email,
            "invoice_id": f"OUTREACH-{plan.offer_id}",
            "subject": plan.subject,
            "text": plan.text,
            "html": plan.html,
        }

        record: Dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "status": "dry_run" if dry_run else "sent",
            "offer_id": plan.offer_id,
            "proposal_ts": plan.proposal_ts,
            "capability_id": plan.capability_id,
            "to": plan.lead_email,
            "subject": plan.subject,
            "input": input_data,
        }

        if not dry_run:
            try:
                result: ExecutionResult = execute(plan.capability_id, input_data)
                record["execution"] = {
                    "output": result.output,
                    "effects": result.effects,
                }
            except Exception as exc:  # pragma: no cover - network/runtime failure
                record["status"] = "error"
                record["error"] = str(exc)

        outreach_log_path.parent.mkdir(parents=True, exist_ok=True)
        with outreach_log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

        sent += 1

    return sent


if __name__ == "__main__":
    count = run_outbound_outreach(max_sends=1, dry_run=True)
    print(json.dumps({"outreach_attempts": count}, indent=2))

