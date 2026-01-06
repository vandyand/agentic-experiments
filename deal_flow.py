import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from executor import execute, ExecutionResult
from schema_tools import hydrate_schema


ROOT = Path(__file__).resolve().parent


def _append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def classify_email_for_deal_flow(email: Dict[str, Any]) -> Dict[str, Any]:
    """Guardian classifier: decide whether an email should enter deal flow."""
    schema_path = ROOT / "schemas" / "io" / "email_lead_classification.json"

    subject = email.get("subject", "")
    body = email.get("body") or email.get("snippet") or ""
    sender = email.get("from", "")

    message = (
        "Classify the following email for potential business lead relevance to our "
        "autonomous billing/reminder SaaS. Fill the EmailLeadClassification fields as follows:\n"
        "- is_offer_like: true if this email plausibly represents a lead, opportunity, partnership, "
        "trial request, billing workflow problem we could solve, or other business offer; false if it "
        "is clearly unrelated (e.g., newsletters, spam, generic notifications).\n"
        "- lead_type: choose the closest of: 'offer', 'billing', 'support', 'newsletter', 'spam', 'other'.\n"
        "- confidence: number between 0.0 and 1.0 indicating confidence in is_offer_like.\n"
        "- reason: short natural-language explanation of your decision.\n\n"
        f"Email sender: {sender}\n"
        f"Email subject: {subject}\n"
        f"Email body:\n{body}\n"
    )

    return hydrate_schema(schema_path, message)


def fetch_candidate_emails(q: str, max_results: int = 10) -> List[Dict[str, Any]]:
    """Fetch candidate lead emails via the get-emails capability."""
    input_data = {"q": q, "maxResults": max_results}
    result: ExecutionResult = execute("get-emails-python", input_data)
    emails = result.output.get("emails") or []
    # These are already normalized in executor._python_get_emails.
    return [e for e in emails if isinstance(e, dict)]


def hydrate_offer_from_email(email: Dict[str, Any]) -> Dict[str, Any]:
    """Use the OfferSpec schema to structure an opportunity from an email."""
    offer_schema_path = ROOT / "x41_bkup" / "capitalism" / "schemas" / "offer_spec_schema.json"

    subject = email.get("subject", "")
    body = email.get("body") or email.get("snippet") or ""
    sender = email.get("from", "")

    message = (
        "Instantiate an OfferSpec JSON object that represents a potential business "
        "opportunity described by an inbound email. Use the email contents below as "
        "the primary signal and fill any missing fields with reasonable placeholders.\n\n"
        f"Email sender: {sender}\n"
        f"Email subject: {subject}\n"
        f"Email body:\n{body}\n\n"
        "The offer should be something our autonomous billing/reminder SaaS could "
        "potentially address. Keep strings concise but informative."
    )

    return hydrate_schema(offer_schema_path, message)


def ingest_offers_from_email(q: str, max_results: int = 5) -> int:
    """High-level ingestion: fetch emails, classify, hydrate OfferSpecs, and log them."""
    emails = fetch_candidate_emails(q=q, max_results=max_results)
    if not emails:
        return 0

    offers_path = ROOT / "runs" / "offers.jsonl"
    classifications_path = ROOT / "runs" / "email_lead_classifications.jsonl"
    ingested = 0

    for email in emails:
        # Guardian: classify email first.
        try:
            classification = classify_email_for_deal_flow(email)
        except Exception as exc:
            _append_jsonl(
                classifications_path,
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "status": "classification_error",
                    "error": str(exc),
                    "email": email,
                },
            )
            continue

        # Log classification decision.
        decision_record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "status": "classified",
            "email": email,
            "classification": classification,
        }
        _append_jsonl(classifications_path, decision_record)

        is_offer_like = bool(classification.get("is_offer_like"))
        confidence = float(classification.get("confidence", 0.0) or 0.0)

        # Only proceed to OfferSpec hydration when guardian agrees with reasonable confidence.
        if not is_offer_like or confidence < 0.6:
            # Also log a filtered entry in offers log for traceability.
            _append_jsonl(
                offers_path,
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "status": "filtered",
                    "source": "email",
                    "email": email,
                    "classification": classification,
                },
            )
            continue

        try:
            offer = hydrate_offer_from_email(email)
        except Exception as exc:
            # Log a degraded record for later inspection.
            _append_jsonl(
                offers_path,
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "status": "hydrate_error",
                    "error": str(exc),
                    "email": email,
                },
            )
            continue

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "status": "ok",
            "source": "email",
            "email": email,
            "offer": offer,
        }
        _append_jsonl(offers_path, record)
        ingested += 1

    return ingested


if __name__ == "__main__":
    # Simple smoke: ingest a small batch of recent emails with a broad query.
    # You can adjust the query string to target more specific leads.
    count = ingest_offers_from_email(q="invoice OR trial OR subscription", max_results=3)
    print(json.dumps({"ingested_offers": count}, indent=2))

