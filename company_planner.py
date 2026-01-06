import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from jsonschema import Draft7Validator

from capabilities import CapabilityRegistry


ROOT = Path(__file__).resolve().parent


def load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def score_capability_for_offer(offer: Dict[str, Any], cap_name: str, cap_tags: List[str]) -> int:
    """Very simple heuristic scoring of capability relevance for an OfferSpec.

    We look for tag/name keywords inside key offer text fields.
    """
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

    # Name tokens
    for tok in name_lower.split():
        if tok and tok in blob:
            score += 2

    # Tags
    for tag in tags_lower:
        if tag and tag in blob:
            score += 3

    return score


def plan_for_offer() -> None:
    # Load and validate the OfferSpec instance.
    offer_schema_path = ROOT / "x41_bkup" / "capitalism" / "schemas" / "offer_spec_schema.json"
    offer_instance_path = ROOT / "business" / "offer_send_invoice_saas.json"

    if not offer_instance_path.is_file():
        raise SystemExit(f"Missing offer instance: {offer_instance_path}")

    offer_schema = load_json(offer_schema_path)
    offer = load_json(offer_instance_path)

    Draft7Validator.check_schema(offer_schema)
    Draft7Validator(offer_schema).validate(offer)

    print(f"Loaded OfferSpec: {offer.get('offer_id', '(no id)')} - {offer.get('name', '(no name)')}")
    print(f"  Tagline: {offer.get('short_tagline', '')}")

    # Load capabilities.
    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")

    registry = CapabilityRegistry.from_index(cap_index)
    caps = registry.all()
    if not caps:
        raise SystemExit("No capabilities loaded from index")

    print(f"\nScoring {len(caps)} capabilities for this offer...")

    scored: List[Tuple[int, str]] = []
    for cap in caps:
        s = score_capability_for_offer(offer, cap.name, cap.tags)
        if s > 0:
            scored.append((s, cap.capability_id))

    if not scored:
        print("  No capabilities scored as relevant by this simple heuristic.")
        return

    scored.sort(key=lambda x: x[0], reverse=True)

    print("\nCapability recommendations (highest score first):")
    for score, cap_id in scored:
        cap = registry.get(cap_id)
        if not cap:
            continue
        print(f"  score={score:2d} -> {cap.capability_id} ({cap.name}) [tags={', '.join(cap.tags) or '(none)'}]")


if __name__ == "__main__":
    plan_for_offer()
