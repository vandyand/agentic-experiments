import json
from pathlib import Path

from jsonschema import Draft7Validator


ROOT = Path(__file__).resolve().parent


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def validate_capability(cap_path: Path, schema_path: Path) -> None:
    schema = load_json(schema_path)
    instance = load_json(cap_path)

    validator = Draft7Validator(schema)
    errors = sorted(validator.iter_errors(instance), key=lambda e: list(e.path))

    print(f"Validating {cap_path.relative_to(ROOT)} against {schema_path.relative_to(ROOT)}")
    if errors:
        for err in errors:
            path = "/".join(str(p) for p in err.path) or "<root>"
            print(f"  [ERROR] at '{path}': {err.message}")
        raise SystemExit(1)
    else:
        print("  OK: instance conforms to CapabilitySpec schema")

    # Lightweight check: ensure all $schema_ref paths exist when they are local paths.
    def check_refs(obj):
        if isinstance(obj, dict):
            if "$schema_ref" in obj:
                ref = obj["$schema_ref"]
                # Only treat as local file if it does not look like a URL.
                if not (ref.startswith("http://") or ref.startswith("https://")):
                    ref_path = ROOT / ref
                    if not ref_path.is_file():
                        print(f"  [ERROR] Missing referenced schema file: {ref}")
                        raise SystemExit(1)
            for v in obj.values():
                check_refs(v)
        elif isinstance(obj, list):
            for v in obj:
                check_refs(v)

    check_refs(instance)
    print("  OK: all local $schema_ref targets exist")


if __name__ == "__main__":
    schema_path = ROOT / "schemas" / "capability_spec_schema.json"
    cap_example = ROOT / "schemas" / "examples" / "send_invoice_email_capability.json"

    if not schema_path.is_file():
        raise SystemExit(f"Missing schema file: {schema_path}")
    if not cap_example.is_file():
        raise SystemExit(f"Missing example capability: {cap_example}")

    validate_capability(cap_example, schema_path)
