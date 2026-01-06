## Autonomous Company – Best Practices

This document captures recurring design patterns and conventions for building and extending the autonomous digital company in this repo.

### Guardian pattern for external inputs

- **Concept**
  - Treat any noisy, untrusted, or high-volume input channel (email inbox, webhooks, logs, scraped data) as a **two-stage pipeline**:
    1. **Guardian classifier (cheap, schema-bound, side-effect free)**.
    2. **Downstream capabilities** (expensive, stateful, or side-effecting).
  - The guardian decides whether an item is worth feeding into deal flow, planning, or execution, and annotates it with structured reasons.

- **Implementation guidelines**
  - **Schema-first classification**
    - Define a strict JSON Schema for the guardian’s decision (e.g., `EmailLeadClassification` in `schemas/io/email_lead_classification.json` with fields like `is_offer_like`, `lead_type`, `confidence`, `reason`).
    - Use `schema_tools.hydrate_schema` (OpenAI `json_of_schema`) to instantiate classifier outputs so they remain machine-consumable and composable.
  - **Side-effect boundaries**
    - Guardians **must not** perform side effects (no emails, payments, external mutations). They only read input and emit structured classification.
    - All side-effecting work happens only in downstream capabilities (e.g., workflow execution, reminders, ledger writes) after guardian approval.
  - **Confidence thresholds**
    - Make the pass/fail rule explicit and simple (e.g., `is_offer_like == True` and `confidence >= 0.6`).
    - Prefer slightly conservative thresholds; it is better to miss a marginal lead than to flood deal flow with noise.
  - **Full-fidelity logging**
    - Log every guardian decision to a dedicated JSONL stream (e.g., `runs/email_lead_classifications.jsonl`) including:
      - Original input excerpt (minimized for privacy where needed).
      - Structured classification result.
      - Timestamps and status (`classified`, `classification_error`).
    - When an item is filtered, also log a lightweight record in the downstream log (e.g., `runs/offers.jsonl` with `status: "filtered"`) so later analysis can see what was *not* ingested.
  - **Graceful degradation**
    - On classification failure (LLM or schema issues), log a `classification_error` record and **skip** downstream processing rather than crashing the whole loop.
    - Keep the guardian function small and easily re-runnable so you can backfill classifications if the schema or prompt improves.

- **Current reference implementation**
  - **Schema**: `schemas/io/email_lead_classification.json` defines the `EmailLeadClassification` decision shape.
  - **Guardian function**: `classify_email_for_deal_flow` in `deal_flow.py` uses `hydrate_schema` against that schema to classify normalized email records.
  - **Deal-flow integration**: `ingest_offers_from_email` in `deal_flow.py`:
    - Calls the guardian for each email.
    - Logs every classification to `runs/email_lead_classifications.jsonl`.
    - Only hydrates `OfferSpec` instances and writes `status: "ok"` offers to `runs/offers.jsonl` when the guardian approves; otherwise writes `status: "filtered"` entries.

Use this pattern for any new external-channel integration (Slack messages, web forms, Node-RED webhooks, Stripe events, etc.) before introducing new capabilities or workflows that depend on those inputs.

