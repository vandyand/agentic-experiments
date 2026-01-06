import json
from pathlib import Path
from typing import Any, Dict

from jsonschema import Draft7Validator

from capabilities import CapabilityRegistry
from executor import execute as execute_capability


ROOT = Path(__file__).resolve().parent


def load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_schema(schema_ref: str) -> Dict[str, Any]:
    """Load a schema referenced by a local $schema_ref path.

    For now we assume refs that do not start with http(s) are relative
    file paths under the repo root.
    """
    if schema_ref.startswith("http://") or schema_ref.startswith("https://"):
        raise ValueError(f"Remote schema refs not supported in this demo: {schema_ref}")
    path = ROOT / schema_ref
    if not path.is_file():
        raise FileNotFoundError(f"Referenced schema not found: {path}")
    return load_json(path)


def dry_run_send_invoice_email() -> None:
    # Load capabilities from index and pick the send-invoice-email capability.
    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")

    registry = CapabilityRegistry.from_index(cap_index)
    cap = registry.get("send-invoice-email")
    if cap is None:
        raise SystemExit("send-invoice-email capability not found in registry")

    print(f"Using capability: {cap.capability_id} ({cap.name})")

    # Resolve IO schemas.
    input_ref = cap.input_schema.get("$schema_ref")
    output_ref = cap.output_schema.get("$schema_ref")
    if not input_ref or not output_ref:
        raise SystemExit("Capability is missing $schema_ref for input or output schema")

    input_schema = resolve_schema(input_ref)
    output_schema = resolve_schema(output_ref)

    # Resolve effect summary schema (assume first effect for now).
    if not cap.effect_schemas:
        raise SystemExit("Capability has no declared effect_schemas")
    effect_ref = cap.effect_schemas[0].summary_schema.get("$schema_ref")
    if not effect_ref:
        raise SystemExit("Effect summary_schema missing $schema_ref")
    effect_schema = resolve_schema(effect_ref)

    # Construct example input/output/effect objects.
    example_input = {
        "to": "customer@example.com",
        "invoice_id": "INV-123",
        "subject": "Your invoice INV-123",
    }

    example_output = {
        "status": "success",
        "message_id": "msg-123",
        "provider": "mock-email-provider",
    }

    example_effect = {
        "status": "queued",
        "provider": "mock-email-provider",
        "message_id": "msg-123",
        "error": "",
    }

    # Validate against schemas.
    print("\nValidating example input against SendInvoiceEmailInput schema...")
    Draft7Validator(input_schema).validate(example_input)
    print("  OK")

    print("\nValidating example output against SendInvoiceEmailOutput schema...")
    Draft7Validator(output_schema).validate(example_output)
    print("  OK")

    print("\nValidating example effect summary against EmailSendEffectSummary schema...")
    Draft7Validator(effect_schema).validate(example_effect)
    print("  OK")

    # Print a summarized dry-run trace structure (no real side-effects).
    dry_run_trace = {
        "capability_id": cap.capability_id,
        "input": example_input,
        "output": example_output,
        "effects": [
            {
                "kind": cap.effect_schemas[0].kind,
                "summary": example_effect,
            }
        ],
    }

    print("\nDry-run trace (schema-validated):")
    print(json.dumps(dry_run_trace, indent=2))


def execute_python_email_capability() -> None:
    """Execute the Python-backed send-invoice-email capability via the executor."""

    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")

    registry = CapabilityRegistry.from_index(cap_index)
    # Pick a capability that is python_function and tagged with email.
    target_id = None
    for cap in registry.all():
        if cap.implementation.kind == "python_function" and "email" in [t.lower() for t in cap.tags]:
            target_id = cap.capability_id
            break

    if not target_id:
        print("No python_function email capability found; skipping executor demo.")
        return

    example_input = {
        "to": "executor@example.com",
        "invoice_id": "EXEC-1",
        "subject": "Executor Test Invoice",
    }

    result = execute_capability(target_id, example_input)

    print("\nExecutor trace (schema-validated):")
    print(
        json.dumps(
            {
                "capability_id": result.capability_id,
                "input": result.input,
                "output": result.output,
                "effects": result.effects,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    dry_run_send_invoice_email()
    execute_python_email_capability()
