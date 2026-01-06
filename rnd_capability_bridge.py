"""Bridge between R&D agent outputs and capability growth / improvement loops.

This module is a first, deliberately simple integration point for Phase 12.5:
it reads agent message logs, flattens recent `rnd_opportunity` messages, and
optionally triggers concrete capability growth actions when we know how to
handle a given opportunity type.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from capability_growth import synthesize_capability, validate_new_capability, register_capability_in_index


ROOT = Path(__file__).resolve().parent


def _iter_agent_messages(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def integrate_rnd_with_capability_growth(max_records: int = 200) -> Dict[str, Any]:
    """Read recent R&D agent outputs and trigger capability growth where possible.

    Current behaviour:
      - Scan the last `max_records` entries in `runs/agent_messages.jsonl`.
      - Extract any outgoing messages with `kind == "rnd_opportunity"`.
      - For each opportunity, record a flattened summary to
        `runs/rnd_opportunities_flat.jsonl`.
      - As a concrete demo, if an opportunity references the known
        `send-payment-reminder-email-python` capability, ensure its spec is
        synthesized, validated, and registered via `capability_growth.py`.
    """

    messages_path = ROOT / "runs" / "agent_messages.jsonl"
    records = _iter_agent_messages(messages_path)
    if not records:
        return {"processed": 0, "synthesized": []}

    # Only look at the tail to limit work.
    tail = records[-max_records:]

    flat_path = ROOT / "runs" / "rnd_opportunities_flat.jsonl"
    flat_path.parent.mkdir(parents=True, exist_ok=True)

    synthesized: List[str] = []
    processed = 0

    with flat_path.open("a", encoding="utf-8") as out:
        for rec in tail:
            outgoing = rec.get("outgoing", []) or []
            for msg in outgoing:
                if msg.get("kind") != "rnd_opportunity":
                    continue
                payload = msg.get("payload", {}) or {}
                cap_id = payload.get("capability_id", "")
                session_id = payload.get("session_id", "unknown")

                flat_record = {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "session_id": session_id,
                    "capability_id": cap_id,
                    "focus": payload.get("focus"),  # may be None
                    "stats": payload.get("stats", {}),
                    "tool_suggestions": payload.get("tool_suggestions", []),
                    "revenue_snapshot": payload.get("revenue_snapshot", {}),
                }
                out.write(json.dumps(flat_record) + "\n")
                processed += 1

                # Concrete demo: if we see the known reminder capability, ensure it exists.
                if cap_id == "send-payment-reminder-email-python" and cap_id not in synthesized:
                    try:
                        spec_path = synthesize_capability(cap_id)
                        validate_new_capability(spec_path)
                        register_capability_in_index(spec_path)
                        synthesized.append(cap_id)
                    except Exception:
                        # For now, we fail soft here; detailed errors can be added later.
                        continue

    summary: Dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "processed": processed,
        "synthesized": synthesized,
    }

    bridge_log = ROOT / "runs" / "rnd_capability_bridge.jsonl"
    with bridge_log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(summary) + "\n")

    return summary


if __name__ == "__main__":
    result = integrate_rnd_with_capability_growth()
    print(json.dumps(result, indent=2))

