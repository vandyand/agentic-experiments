"""Demo script: agent persona using the FormalReasoner.

This script wires the `FormalReasoningPersona` into the existing
`AgentPersona` framework and runs a few example queries against the
configured formal KB (KBpedia N3, OpenCyc OWL, or the built-in demo
ontology).

Usage (from repo root):

    . .venv/bin/activate
    export FORMAL_KB_PATH="./data/formal/kbpedia_reference_concepts.n3"  # or any supported RDF/OWL file
    python -m demos.formal_agent_demo

If `FORMAL_KB_PATH` is not set or the file is missing/invalid, the
persona falls back to the tiny demo ontology (Human → Mammal → Animal),
so this script is always runnable.
"""

from __future__ import annotations

from pathlib import Path
from pprint import pprint
import os
import sys

# Ensure repo root is on sys.path when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Prefer the real KBpedia file by default if available so the persona
# uses a non-trivial ontology without extra environment setup.
_kbpedia_n3 = ROOT / "data" / "formal" / "kbpedia_reference_concepts.n3"
if "FORMAL_KB_PATH" not in os.environ and _kbpedia_n3.is_file():
    os.environ["FORMAL_KB_PATH"] = str(_kbpedia_n3)

from agent_persona import (  # noqa: E402
    AgentMessage,
    bootstrap_default_personas,
    get_persona,
)


def _send_formal_query(op: str, payload: dict) -> dict:
    """Helper to send a single formal_query message and return the response payload.

    This uses the in-process `formal_reasoner` persona created by
    `bootstrap_default_personas()`.
    """

    persona = get_persona("formal_reasoner")
    if persona is None:
        raise SystemExit("formal_reasoner persona is not registered; check bootstrap_default_personas().")

    msg = AgentMessage(
        kind="formal_query",
        payload={"op": op, **payload},
        source="formal_agent_demo",
        target="formal_reasoner",
    )

    outgoing = persona.tick(msg)
    if not outgoing:
        return {"success": False, "error": "No response from formal_reasoner persona"}

    # For this demo we expect exactly one response.
    return outgoing[0].payload


def main() -> None:
    bootstrap_default_personas()

    print("=== FormalReasoningPersona demo ===\n")

    # 1) Simple is_a query
    print("1) is_a('Human', 'Animal')")
    result_is_a = _send_formal_query("is_a", {"entity": "Human", "class": "Animal"})
    pprint(result_is_a)
    print()

    # 2) Ancestors of a class
    print("2) ancestors('Human')  (show first 10 if many)")
    result_anc = _send_formal_query("ancestors", {"class": "Human"})
    if result_anc.get("success") and isinstance(result_anc.get("result"), list):
        trimmed = list(result_anc["result"][:10])
        result_anc = {**result_anc, "result": trimmed}
    pprint(result_anc)
    print()

    # 3) Descendants of a class
    print("3) descendants('Animal')  (show first 10 if many)")
    result_desc = _send_formal_query("descendants", {"class": "Animal"})
    if result_desc.get("success") and isinstance(result_desc.get("result"), list):
        trimmed = list(result_desc["result"][:10])
        result_desc = {**result_desc, "result": trimmed}
    pprint(result_desc)
    print()

    # 4) Entailment stub
    print("4) entails('Human', 'is_a', 'Animal')")
    result_entails = _send_formal_query(
        "entails",
        {"subject": "Human", "predicate": "is_a", "object": "Animal"},
    )
    pprint(result_entails)
    print()

    print("Demo complete. For KBpedia-backed runs, ensure FORMAL_KB_PATH is set.")


if __name__ == "__main__":  # pragma: no cover
    main()
