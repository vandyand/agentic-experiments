import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

from web_tools import wikidata_sparql


ROOT = Path(__file__).resolve().parent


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


def _append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def _build_company_lookup_query(name: str) -> str:
    # Simple label-based lookup; could be extended with more signals later.
    return f"""
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?company ?companyLabel ?industry ?industryLabel ?country ?countryLabel ?hq ?hqLabel ?inception WHERE {{
  ?company rdfs:label ?companyLabel .
  FILTER (LANG(?companyLabel) = "en").
  FILTER (STR(?companyLabel) = "{name.replace('"', '\\"')}")

  OPTIONAL {{ ?company wdt:P452 ?industry . ?industry rdfs:label ?industryLabel . FILTER (LANG(?industryLabel) = "en") }}
  OPTIONAL {{ ?company wdt:P17 ?country . ?country rdfs:label ?countryLabel . FILTER (LANG(?countryLabel) = "en") }}
  OPTIONAL {{ ?company wdt:P159 ?hq . ?hq rdfs:label ?hqLabel . FILTER (LANG(?hqLabel) = "en") }}
  OPTIONAL {{ ?company wdt:P571 ?inception }}
}}
LIMIT 5
"""


def enrich_single_offer(offer_rec: Dict[str, Any]) -> Dict[str, Any]:
    """Enrich a single offer record with Wikidata attributes if possible."""
    offer = offer_rec.get("offer")
    if not isinstance(offer, dict):
        return {
            "status": "skipped",
            "reason": "missing_offer",
            "source_rec": offer_rec,
        }

    # For now we just look at the email sender domain as a proxy "company name".
    email = offer_rec.get("email") or {}
    sender = str(email.get("from", "")).strip()
    if not sender or "@" not in sender:
        return {
            "status": "skipped",
            "reason": "no_sender",
            "offer_id": offer.get("offer_id"),
        }

    # Very naive extraction: domain without local part; agentic refinement can
    # improve this in later iterations.
    _, domain = sender.split("@", 1)
    domain = domain.strip().lower()
    # Strip common mail hosts to avoid e.g. "gmail.com" lookups.
    if domain in {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com"}:
        return {
            "status": "skipped",
            "reason": "generic_email_domain",
            "offer_id": offer.get("offer_id"),
        }

    # Use the domain (minus TLD) as a rough company name guess.
    company_guess = domain.split(".")[0]
    if not company_guess:
        return {
            "status": "skipped",
            "reason": "empty_company_guess",
            "offer_id": offer.get("offer_id"),
        }

    sparql = _build_company_lookup_query(company_guess)

    try:
        data = wikidata_sparql(sparql)
    except Exception as exc:
        return {
            "status": "error",
            "reason": "wikidata_query_failed",
            "error": str(exc),
            "offer_id": offer.get("offer_id"),
        }

    rows: List[Dict[str, Any]] = []
    head = data.get("head", {})
    vars_ = head.get("vars", []) or []
    bindings = data.get("results", {}).get("bindings", []) or []
    for b in bindings:
        row: Dict[str, Any] = {}
        for v in vars_:
            cell = b.get(v)
            if isinstance(cell, dict):
                row[v] = cell.get("value")
            else:
                row[v] = None
        rows.append(row)

    if not rows:
        return {
            "status": "no_match",
            "offer_id": offer.get("offer_id"),
            "company_guess": company_guess,
        }

    top = rows[0]
    enrichment = {
        "company_guess": company_guess,
        "wikidata_uri": top.get("company"),
        "company_label": top.get("companyLabel"),
        "industry_label": top.get("industryLabel"),
        "country_label": top.get("countryLabel"),
        "hq_label": top.get("hqLabel"),
        "inception": top.get("inception"),
    }

    return {
        "status": "ok",
        "ts": datetime.now(timezone.utc).isoformat(),
        "offer_id": offer.get("offer_id"),
        "source_ts": offer_rec.get("ts"),
        "source": offer_rec.get("source"),
        "email_from": sender,
        "enrichment": enrichment,
    }


def enrich_all_offers() -> int:
    """Read runs/offers.jsonl and write enrichments to runs/offers_enriched.jsonl."""
    offers_path = ROOT / "runs" / "offers.jsonl"
    out_path = ROOT / "runs" / "offers_enriched.jsonl"

    written = 0
    for rec in _iter_jsonl(offers_path):
        if rec.get("status") != "ok":
            continue
        result = enrich_single_offer(rec)
        if result.get("status") != "ok":
            # Still log non-ok statuses for observability.
            _append_jsonl(out_path, result)
            continue
        _append_jsonl(out_path, result)
        written += 1

    return written


if __name__ == "__main__":
    count = enrich_all_offers()
    print(json.dumps({"enriched_offers": count}, indent=2))

