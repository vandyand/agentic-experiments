from pathlib import Path

from schema_tools import gen_vetted_schema


ROOT = Path(__file__).resolve().parent


def main() -> None:
    out_path = ROOT / "schemas" / "io" / "email_lead_classification.json"
    message = (
        "Create a strict JSON Schema named EmailLeadClassification for classifying whether an email "
        "looks like a potential business lead or offer.\n"
        "The instance must be an object with:\n"
        "- is_offer_like: boolean, required. True if the email content suggests a potential customer, "
        "partnership, trial, billing workflow opportunity, or other business lead; false otherwise.\n"
        "- lead_type: string, required. One of: 'offer', 'billing', 'support', 'newsletter', 'spam', 'other'.\n"
        "- confidence: number, required. A score between 0.0 and 1.0 representing confidence in is_offer_like.\n"
        "- reason: string, required. A short natural-language explanation of the classification decision.\n"
        "The schema should forbid additional properties and include all properties in 'required'."
    )
    gen_vetted_schema(message, out_path)
    print(f"Generated schema at {out_path}")


if __name__ == "__main__":
    main()

