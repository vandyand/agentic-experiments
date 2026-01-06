import datetime as dt
import importlib
import inspect
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

from jsonschema import Draft7Validator
import requests

from capabilities import CapabilityRegistry
from kagl.capabilities import (
    fetch_competition_metadata,
    download_competition_data,
    build_submission_from_predictions,
    submit_solution,
    fetch_leaderboard,
)


ROOT = Path(__file__).resolve().parent


@dataclass
class ExecutionResult:
    capability_id: str
    input: Dict[str, Any]
    output: Dict[str, Any]
    effects: List[Dict[str, Any]]


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _resolve_schema(schema_ref: str) -> Dict[str, Any]:
    if schema_ref.startswith("http://") or schema_ref.startswith("https://"):
        raise ValueError(f"Remote schema refs not supported: {schema_ref}")
    path = ROOT / schema_ref
    if not path.is_file():
        raise FileNotFoundError(f"Schema ref not found: {path}")
    return _load_json(path)


def _python_send_invoice_email(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Real HTTP-based implementation for send-invoice-email-python.

    Calls the external PragmagEn email service, then adapts the response into
    our output/effect schemas.
    """
    to = input_data.get("to", "")
    invoice_id = input_data.get("invoice_id", "")
    subject = input_data.get("subject") or f"Invoice {invoice_id or ''}".strip()

    base_url = os.getenv("EMAIL_SERVICE_URL", "https://pragmagen.xyz/email")
    api_key = os.getenv("EMAIL_SERVICE_API_KEY", "pragmagen-email-service-key")
    url = base_url.rstrip("/") + "/send-email"

    text_body = input_data.get(
        "text",
        f"Hello,\n\nThis is an automated invoice email for invoice {invoice_id or ''}.\n",
    )
    html_body = input_data.get(
        "html",
        f"<p>Hello,</p><p>This is an automated invoice email for invoice <strong>{invoice_id or ''}</strong>.</p>",
    )

    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
    }
    payload = {
        "to": to,
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=20)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # pragma: no cover - network failure path
        message_id = f"error-{invoice_id or 'unknown'}"
        output = {
            "status": "failed",
            "message_id": message_id,
            "provider": "pragmagen-email",
        }
        effect_summary = {
            "status": "failed",
            "provider": "pragmagen-email",
            "message_id": message_id,
            "error": str(exc),
        }
        print(f"[executor] Email send failed for {to!r} invoice {invoice_id!r}: {exc}")
        return output, effect_summary

    success = bool(data.get("success"))
    message_id = data.get("messageId") or f"unknown-{invoice_id or 'unknown'}"

    output = {
        "status": "success" if success else "failed",
        "message_id": message_id,
        "provider": "pragmagen-email",
    }

    effect_summary = {
        "status": "sent" if success else "failed",
        "provider": "pragmagen-email",
        "message_id": message_id,
        "error": "" if success else (data.get("error") or ""),
    }

    print(f"[executor] Sent invoice email via PragmagEn to {to!r} for invoice {invoice_id!r} -> {message_id}")

    return output, effect_summary


def _python_get_unread_emails(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """HTTP-based implementation for get-unread-emails-python.

    Calls the PragmagEn email service /get-unread-emails endpoint and adapts the
    response into our output/effect schemas.
    """
    base_url = os.getenv("EMAIL_SERVICE_URL", "https://pragmagen.xyz/email")
    api_key = os.getenv("EMAIL_SERVICE_API_KEY", "pragmagen-email-service-key")
    url = base_url.rstrip("/") + "/get-unread-emails"

    max_results = input_data.get("maxResults")
    page_token = input_data.get("pageToken")

    params: Dict[str, Any] = {}
    if isinstance(max_results, int):
        params["maxResults"] = max_results
    if isinstance(page_token, str) and page_token:
        params["pageToken"] = page_token

    headers = {
        "x-api-key": api_key,
    }

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=20)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # pragma: no cover - network failure path
        output = {
            "success": False,
            "emails": [],
            "nextPageToken": None,
            "resultSizeEstimate": 0,
        }
        effect_summary = {
            "total_unread": 0,
            "fetched_count": 0,
            "first_subject": str(exc),
        }
        print(f"[executor] get-unread-emails failed: {exc}")
        return output, effect_summary

    success = bool(data.get("success"))
    emails = data.get("emails") or []
    next_page_token = data.get("nextPageToken")
    result_size = int(data.get("resultSizeEstimate") or 0)

    # Coerce each email to the expected summary shape; allow additionalProperties via schema.
    normalized_emails: List[Dict[str, Any]] = []
    for e in emails:
        if not isinstance(e, dict):
            continue
        normalized_emails.append(
            {
                "id": str(e.get("id", "")),
                "from": str(e.get("from", "")),
                "subject": str(e.get("subject", "")),
                "snippet": str(e.get("snippet", "")),
            }
        )

    output = {
        "success": success,
        "emails": normalized_emails,
        "nextPageToken": next_page_token,
        "resultSizeEstimate": result_size,
    }

    fetched_count = len(normalized_emails)
    first_subject = normalized_emails[0]["subject"] if fetched_count > 0 else ""

    effect_summary = {
        "total_unread": result_size,
        "fetched_count": fetched_count,
        "first_subject": first_subject,
    }

    print(f"[executor] Fetched {fetched_count} unread emails (estimated total {result_size})")

    return output, effect_summary


def _python_get_emails(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """HTTP-based implementation for get-emails-python.

    Calls the PragmagEn email service /get-emails endpoint and adapts the
    response into our output/effect schemas.
    """
    base_url = os.getenv("EMAIL_SERVICE_URL", "https://pragmagen.xyz/email")
    api_key = os.getenv("EMAIL_SERVICE_API_KEY", "pragmagen-email-service-key")
    url = base_url.rstrip("/") + "/get-emails"

    max_results = input_data.get("maxResults")
    max_alt = input_data.get("max")
    page_token = input_data.get("pageToken")
    q = input_data.get("q")

    params: Dict[str, Any] = {}
    if isinstance(max_results, int):
        params["maxResults"] = max_results
    elif isinstance(max_alt, int):
        params["maxResults"] = max_alt
    if isinstance(page_token, str) and page_token:
        params["pageToken"] = page_token
    if isinstance(q, str) and q:
        params["q"] = q

    headers = {
        "x-api-key": api_key,
    }

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=20)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # pragma: no cover - network failure path
        output = {
            "success": False,
            "emails": [],
            "nextPageToken": None,
            "resultSizeEstimate": 0,
        }
        effect_summary = {
            "total_matched": 0,
            "fetched_count": 0,
            "first_subject": str(exc),
        }
        print(f"[executor] get-emails failed: {exc}")
        return output, effect_summary

    success = bool(data.get("success"))
    emails = data.get("emails") or []
    next_page_token = data.get("nextPageToken")
    result_size = int(data.get("resultSizeEstimate") or 0)

    # Normalize emails; allow additionalProperties by schema.
    normalized_emails: List[Dict[str, Any]] = []
    for e in emails:
        if not isinstance(e, dict):
            continue
        normalized_emails.append(
            {
                "id": str(e.get("id", "")),
                "from": str(e.get("from", "")),
                "to": str(e.get("to", "")),
                "subject": str(e.get("subject", "")),
                "date": str(e.get("date", "")),
                "body": str(e.get("body", "")),
                "snippet": str(e.get("snippet", "")),
            }
        )

    output = {
        "success": success,
        "emails": normalized_emails,
        "nextPageToken": next_page_token,
        "resultSizeEstimate": result_size,
    }

    fetched_count = len(normalized_emails)
    first_subject = normalized_emails[0]["subject"] if fetched_count > 0 else ""

    effect_summary = {
        "total_matched": result_size,
        "fetched_count": fetched_count,
        "first_subject": first_subject,
    }

    print(f"[executor] Fetched {fetched_count} emails (estimated total {result_size})")

    return output, effect_summary


def _python_record_payment_event(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Local ledger implementation for record-payment-event-python.

    Appends the payment event to runs/payments.jsonl and returns a summary.
    """
    from logging_utils import _append_jsonl  # type: ignore

    payments_path = ROOT / "runs" / "payments.jsonl"

    payment_id = str(input_data.get("payment_id", ""))
    amount = float(input_data.get("amount", 0))
    currency = str(input_data.get("currency", "USD"))
    source = str(input_data.get("source", "mock"))
    occurred_at = str(input_data.get("occurred_at", ""))

    record = {
        "payment_id": payment_id,
        "amount": amount,
        "currency": currency,
        "source": source,
        "occurred_at": occurred_at,
    }
    _append_jsonl(payments_path, record)

    output = {
        "success": True,
        "stored": True,
        "ledger_path": str(payments_path),
    }

    effect_summary = {
        "payment_id": payment_id,
        "amount": amount,
        "currency": currency,
        "source": source,
    }

    print(f"[executor] Recorded payment event {payment_id!r} amount={amount} {currency} source={source}")

    return output, effect_summary


def _impl_kaggle_fetch_competition_metadata(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    output = fetch_competition_metadata(input_data)
    effect = {
        "competition_id": str(input_data.get("competition_id", "")),
        "fetched_at": dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat(),
        "source": "stub",
        "notes": "Stubbed context; enrich from local analysis and downloads.",
    }
    return output, effect


def _impl_kaggle_download_competition_data(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    output = download_competition_data(input_data)
    files = output.get("files") or []
    effect = {
        "competition_id": output.get("competition_id", ""),
        "download_dir": output.get("download_dir", ""),
        "file_count": len(files),
        "bytes_downloaded": sum(int(f.get("size_bytes", 0)) for f in files),
        "completed_at": dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat(),
    }
    return output, effect


def _impl_kaggle_build_submission(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    output = build_submission_from_predictions(input_data)
    effect = {
        "competition_id": output.get("competition_id", ""),
        "submission_path": output.get("submission_path", ""),
        "row_count": int(output.get("row_count", 0)),
        "completed_at": dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat(),
    }
    return output, effect


def _impl_kaggle_submit_solution(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    output = submit_solution(input_data)
    effect = {
        "competition_id": output.get("competition_id", ""),
        "submission_path": output.get("submission_path", ""),
        "status": output.get("status", ""),
        "submitted_at": dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat(),
    }
    return output, effect


def _impl_kaggle_fetch_leaderboard(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    output = fetch_leaderboard(input_data)
    subs = output.get("submissions") or []
    best_public = None
    for s in subs:
        score = s.get("public_score")
        if isinstance(score, (int, float)):
            if best_public is None or score > best_public:
                best_public = score
    effect = {
        "competition_id": output.get("competition_id", ""),
        "submission_count": len(subs),
        "best_public_score": best_public,
        "fetched_at": dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat(),
    }
    return output, effect


def _impl_sklearn_fetch_doc(input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Python implementation for `sklearn-fetch-doc-python`.

    Resolves a sklearn estimator/transformer class and returns its module,
    qualified name, constructor signature, and docstring.
    """

    name = str(input_data.get("name", "")).strip()
    if not name:
        raise ValueError("name is required")
    qualified_name_in = str(input_data.get("qualified_name") or "").strip()

    cls = None
    module_name = ""

    # 1. If a fully-qualified name is given, try that first.
    if qualified_name_in:
        try:
            mod_path, _, attr = qualified_name_in.rpartition(".")
            if not mod_path or not attr:
                raise ValueError(f"Invalid qualified_name: {qualified_name_in!r}")
            mod = importlib.import_module(mod_path)
            candidate = getattr(mod, attr)
            cls = candidate
            module_name = mod.__name__
        except Exception as exc:
            raise ValueError(f"Could not resolve qualified_name {qualified_name_in!r}: {exc}") from exc

    # 2. Otherwise, search sklearn's registered estimators by short name.
    if cls is None:
        try:
            from sklearn.utils import all_estimators  # type: ignore
        except Exception as exc:  # pragma: no cover - defensive
            raise RuntimeError("scikit-learn is required for sklearn-fetch-doc-python") from exc

        matches = [(n, c) for (n, c) in all_estimators() if n == name]
        if not matches:
            raise ValueError(f"Could not find a sklearn estimator/transformer named {name!r}.")
        _, cls = matches[0]
        module = inspect.getmodule(cls)
        module_name = module.__name__ if module is not None else ""
        qualified_name_in = f"{module_name}.{cls.__name__}" if module_name else cls.__name__

    # Basic role classification: estimator vs transformer vs unknown.
    kind = "unknown"
    if hasattr(cls, "fit") and hasattr(cls, "predict"):
        kind = "estimator"
    if hasattr(cls, "fit") and (hasattr(cls, "transform") or hasattr(cls, "fit_transform")):
        # Prefer transformer label when both apply.
        kind = "transformer" if kind == "unknown" else kind

    # Extract signature and docstring.
    try:
        sig = str(inspect.signature(cls))
    except Exception:
        sig = ""

    doc = inspect.getdoc(cls) or ""

    output = {
        "name": cls.__name__,
        "module": module_name,
        "qualified_name": qualified_name_in,
        "kind": kind,
        "signature": sig,
        "docstring": doc,
    }

    effect = {
        "name": output["name"],
        "qualified_name": output["qualified_name"],
        "fetched_at": dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat(),
    }

    return output, effect


_PYTHON_CAP_IMPLS = {
    "send-invoice-email-python": _python_send_invoice_email,
    # For now, reuse the same implementation for payment reminders.
    "send-payment-reminder-email-python": _python_send_invoice_email,
    "get-unread-emails-python": _python_get_unread_emails,
    "get-emails-python": _python_get_emails,
    "record-payment-event-python": _python_record_payment_event,
    "kaggle-fetch-competition-metadata": _impl_kaggle_fetch_competition_metadata,
    "kaggle-download-competition-data": _impl_kaggle_download_competition_data,
    "kaggle-build-submission": _impl_kaggle_build_submission,
    "kaggle-submit-solution": _impl_kaggle_submit_solution,
    "kaggle-fetch-leaderboard": _impl_kaggle_fetch_leaderboard,
    "sklearn-fetch-doc-python": _impl_sklearn_fetch_doc,
}


def _load_node_red_bindings() -> Dict[str, Any]:
    """Load Node-RED capability bindings config if present."""
    bindings_path = ROOT / "node_red_capability_bindings.json"
    if not bindings_path.is_file():
        return {}
    return _load_json(bindings_path)


def _execute_node_red(capability_id: str, input_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Execute a Node-RED backed capability via HTTP.

    This expects a binding entry in node_red_capability_bindings.json and an
    environment variable NODE_RED_BASE_URL, e.g. http://localhost:1880.

    The Node-RED flow is expected to:
    - Accept a JSON body matching the capability input schema.
    - Return a JSON object matching the capability output schema.
    - Optionally include an `effects` array of effect summaries; if not
      present, we synthesize a minimal effect summary from the output.
    """
    bindings = _load_node_red_bindings()
    binding = bindings.get(capability_id)
    if not binding:
        raise NotImplementedError(f"No Node-RED binding configured for {capability_id!r}")

    base_url = os.getenv("NODE_RED_BASE_URL")
    if not base_url:
        raise RuntimeError("NODE_RED_BASE_URL is not set; cannot call Node-RED backend.")

    method = binding.get("method", "POST").upper()
    path = binding.get("path", "/")
    timeout_ms = int(binding.get("timeout_ms", 5000))

    url = base_url.rstrip("/") + path

    resp = requests.request(method, url, json=input_data, timeout=timeout_ms / 1000.0)
    resp.raise_for_status()
    data = resp.json()

    if not isinstance(data, dict):
        raise ValueError(f"Unexpected Node-RED response shape (expected object), got: {type(data)}")

    output = data.get("output", data)
    effects = data.get("effects")

    if not effects:
        effects = [
            {
                "status": output.get("status", "success"),
                "provider": "node-red",
                "message_id": output.get("message_id", ""),
                "error": "",
            }
        ]

    # Return first effect summary; executor will wrap it with kind metadata.
    return output, effects[0]


def execute(capability_id: str, input_data: Dict[str, Any]) -> ExecutionResult:
    """Execute a capability by id using its declared implementation.

    Currently supports implementation.kind == "python_function" only.
    """
    cap_index = ROOT / "schemas" / "capabilities" / "index.json"
    if not cap_index.is_file():
        raise SystemExit(f"Missing capability index: {cap_index}")

    registry = CapabilityRegistry.from_index(cap_index)
    cap = registry.get(capability_id)
    if cap is None:
        raise ValueError(f"Unknown capability_id: {capability_id}")

    # Resolve and validate input
    input_ref = cap.input_schema.get("$schema_ref")
    if not input_ref:
        raise ValueError("Capability is missing $schema_ref for input_schema")
    input_schema = _resolve_schema(input_ref)
    Draft7Validator(input_schema).validate(input_data)

    if cap.implementation.kind == "python_function":
        impl = _PYTHON_CAP_IMPLS.get(capability_id)
        if impl is None:
            raise NotImplementedError(f"No Python implementation registered for {capability_id!r}")
        output, effect_summary = impl(input_data)
    elif cap.implementation.kind == "node_red":
        output, effect_summary = _execute_node_red(capability_id, input_data)
    else:
        raise NotImplementedError(
            f"Executor only supports python_function and node_red, got {cap.implementation.kind!r}"
        )

    # Validate output and effect summary
    output_ref = cap.output_schema.get("$schema_ref")
    if not output_ref:
        raise ValueError("Capability is missing $schema_ref for output_schema")
    output_schema = _resolve_schema(output_ref)
    Draft7Validator(output_schema).validate(output)

    if not cap.effect_schemas:
        raise ValueError("Capability has no effect_schemas; expected at least one")
    effect_ref = cap.effect_schemas[0].summary_schema.get("$schema_ref")
    if not effect_ref:
        raise ValueError("Effect summary_schema missing $schema_ref")
    effect_schema = _resolve_schema(effect_ref)
    Draft7Validator(effect_schema).validate(effect_summary)

    return ExecutionResult(
        capability_id=capability_id,
        input=input_data,
        output=output,
        effects=[{"kind": cap.effect_schemas[0].kind, "summary": effect_summary}],
    )


if __name__ == "__main__":
    # Simple smoke test: execute the Python-backed send-invoice capability.
    example_input = {
        "to": "smoke@example.com",
        "invoice_id": "SMOKE-1",
        "subject": "Smoke Test Invoice",
    }
    result = execute("send-invoice-email-python", example_input)
    print("ExecutionResult:")
    print(json.dumps(
        {
            "capability_id": result.capability_id,
            "input": result.input,
            "output": result.output,
            "effects": result.effects,
        },
        indent=2,
    ))
