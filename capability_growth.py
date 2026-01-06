import json
from pathlib import Path
from typing import Any, Dict, List

from jsonschema import Draft7Validator

from capabilities import CapabilityRegistry
from schema_tools import hydrate_schema


ROOT = Path(__file__).resolve().parent


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def detect_missing_capabilities_for_offer(offer: Dict[str, Any], registry: CapabilityRegistry) -> List[str]:
    """Very simple heuristic: if offer talks about reminders but we have no
    capability with 'reminder' in its id, name, or tags, propose a
    send-payment-reminder-email-python capability.
    """
    text_fields = [
        offer.get("short_tagline", ""),
        offer.get("detailed_description", ""),
        offer.get("solution_outline", ""),
        " ".join(offer.get("core_pain_points", []) or []),
    ]
    blob = " \n".join(t.lower() for t in text_fields if isinstance(t, str))

    wants_reminders = "reminder" in blob or "reminders" in blob

    has_reminder_cap = False
    for cap in registry.all():
        if "reminder" in cap.capability_id.lower() or "reminder" in cap.name.lower():
            has_reminder_cap = True
            break
        if any("reminder" in t.lower() for t in cap.tags):
            has_reminder_cap = True
            break

    missing: List[str] = []
    if wants_reminders and not has_reminder_cap:
        missing.append("send-payment-reminder-email-python")

    return missing


def synthesize_capability(capability_id: str) -> Path:
    """Use OpenAI json_of_schema to hydrate a new CapabilitySpec instance.

    The new spec is written under schemas/examples/ and the path is returned.
    """
    schema_path = ROOT / "schemas" / "capability_spec_schema.json"
    if not schema_path.is_file():
        raise SystemExit(f"Missing CapabilitySpec schema: {schema_path}")

    if capability_id == "send-payment-reminder-email-python":
        message = (
            "Instantiate a CapabilitySpec for send_payment_reminder_email_python, "
            "a Python function that sends polite payment reminder emails based on "
            "overdue invoice information. Use capability_id 'send-payment-reminder-email-python', "
            "name 'Send Payment Reminder Email (Python Mock)', and tags ['billing','email','reminder']. "
            "Reuse the same input_schema and output_schema shape as the existing send_invoice_email "
            "capability (to, invoice_id, optional subject for input; status, optional message_id and "
            "provider for output). For effect_schemas, use a single effect of kind 'email.send' with "
            "summary_schema matching the existing EmailSendEffectSummary shape (status, provider, "
            "message_id, error). Set implementation.kind to 'python_function'."
        )
    else:
        raise ValueError(f"Don't know how to synthesize capability_id={capability_id!r}")

    instance = hydrate_schema(schema_path, message)

    out_path = ROOT / "schemas" / "examples" / f"{capability_id}.json"
    _save_json(out_path, instance)
    return out_path


def validate_new_capability(path: Path) -> None:
    schema_path = ROOT / "schemas" / "capability_spec_schema.json"
    schema = _load_json(schema_path)
    instance = _load_json(path)

    Draft7Validator.check_schema(schema)
    Draft7Validator(schema).validate(instance)


def register_capability_in_index(path: Path) -> None:
    index_path = ROOT / "schemas" / "capabilities" / "index.json"
    index = _load_json(index_path)
    rel = str(path.relative_to(ROOT))
    caps = index.get("capabilities", [])
    if rel not in caps:
        caps.append(rel)
        index["capabilities"] = caps
        _save_json(index_path, index)


def main() -> None:
    # Load and validate the OfferSpec instance.
    offer_schema_path = ROOT / "x41_bkup" / "capitalism" / "schemas" / "offer_spec_schema.json"
    offer_instance_path = ROOT / "business" / "offer_send_invoice_saas.json"

    if not offer_instance_path.is_file():
        raise SystemExit(f"Missing offer instance: {offer_instance_path}")

    offer_schema = _load_json(offer_schema_path)
    offer = _load_json(offer_instance_path)

    Draft7Validator.check_schema(offer_schema)
    Draft7Validator(offer_schema).validate(offer)

    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")

    registry = CapabilityRegistry.from_index(cap_index)

    missing = detect_missing_capabilities_for_offer(offer, registry)
    if not missing:
        print("No missing capabilities detected for current offer by this heuristic.")
        return

    print("Missing capabilities detected:")
    for cid in missing:
        print(f"  - {cid}")

    for cid in missing:
        out_path = synthesize_capability(cid)
        print(f"Synthesized CapabilitySpec at {out_path}")
        validate_new_capability(out_path)
        register_capability_in_index(out_path)
        print(f"Registered {cid} in schemas/capabilities/index.json")


if __name__ == "__main__":
    main()
