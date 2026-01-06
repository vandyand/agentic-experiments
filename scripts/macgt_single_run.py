#!/usr/bin/env python3
"""
Run a single MACGT (multi-agent code generation team) pass on a
LLM-generated coding challenge.

This script:
1. Asks a small JSON-schema LLM helper to design a coding challenge brief.
2. Instantiates a `MacgtCodingChallenge` via `macgt_challenges.generate_coding_challenge`.
3. Boots the default personas (including `aider_codegen` and `macgt_team`).
4. Sends the challenge to `macgt_team` and prints the result.

Usage:
    python scripts/macgt_single_run.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

# Ensure the repo root is on sys.path so we can import local modules when
# running this script as `python scripts/macgt_single_run.py`.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schema_tools import SchemaToolError, hydrate_schema
from macgt_challenges import CodingChallenge, generate_coding_challenge
from agent_persona import AgentMessage, bootstrap_default_personas, get_persona


def _generate_design_brief() -> Dict[str, Any]:
    """Use an LLM + JSON Schema to generate a challenge design brief.

    The brief includes:
      - instruction: natural-language description of the coding problem to design.
      - difficulty: easy|medium|hard
      - tags: optional list of topical tags.

    Falls back to a simple hard-coded brief if the LLM backend is not
    available, so that the script remains runnable without API keys.
    """

    brief_schema_path = REPO_ROOT / "schemas" / "macgt" / "challenge_design_brief.json"

    system_prompt = (
        "You are a curriculum designer for an autonomous multi-agent code "
        "generation lab.\n"
        "Design a single Python coding challenge that is interesting for "
        "LLM-based solvers and can be evaluated automatically via tests.\n"
        "Return STRICT JSON with keys: instruction, difficulty, tags.\n"
        "- instruction: describe the problem clearly but concisely.\n"
        "- difficulty: one of ['easy', 'medium', 'hard'] appropriate for "
        "  a 15–30 minute exercise.\n"
        "- tags: 1–4 short topical tags.\n"
    )

    user_prompt = (
        "Propose a new coding challenge that avoids trivial textbook patterns "
        "(like simple FizzBuzz or pure sorting) and instead emphasizes some "
        "combination of data structures, reasoning about edge cases, or "
        "performance trade-offs.\n"
        "Prefer problems that:\n"
        "- Can be solved with a single function in under ~50 lines.\n"
        "- Have a clear input/output contract.\n"
        "- Admit multiple implementation strategies.\n"
    )

    try:
        # Combine system and user prompts into a single message string,
        # following the hydrate_schema pattern used elsewhere in the repo.
        message = f"{system_prompt}\n\n{user_prompt}"
        result = hydrate_schema(brief_schema_path, message)
        # Best-effort validation of required fields.
        instruction = str(result.get("instruction", "")).strip()
        difficulty = str(result.get("difficulty", "medium")).strip()
        tags_val = result.get("tags") or []
        tags: List[str] = [str(t) for t in tags_val] if isinstance(tags_val, list) else []
        if not instruction:
            raise ValueError("LLM returned empty instruction")
        if difficulty not in ("easy", "medium", "hard"):
            difficulty = "medium"
        return {
            "instruction": instruction,
            "difficulty": difficulty,
            "tags": tags,
            "llm_generated": True,
        }
    except (SchemaToolError, Exception) as exc:
        print(
            f"[macgt_single_run] WARNING: falling back to static design brief "
            f"because LLM generation failed: {exc}",
            file=sys.stderr,
        )
        return {
            "instruction": (
                "Design a function that takes a list of integers and returns the "
                "length of the longest contiguous subarray whose sum is divisible "
                "by a given positive integer k."
            ),
            "difficulty": "medium",
            "tags": ["arrays", "prefix-sums", "modulo"],
            "llm_generated": False,
        }


def main() -> int:
    print("[macgt_single_run] Repo root:", REPO_ROOT)

    # 1) Generate a design brief for the coding challenge.
    design = _generate_design_brief()
    print("[macgt_single_run] Design brief:")
    print(json.dumps(design, indent=2, ensure_ascii=False))

    # 2) Instantiate a MacgtCodingChallenge from the brief.
    instruction = design["instruction"]
    difficulty = design.get("difficulty", "medium")
    tags = design.get("tags") or []

    print(f"\n[macgt_single_run] Generating coding challenge (difficulty={difficulty!r})...")
    challenge: CodingChallenge = generate_coding_challenge(
        instruction=instruction,
        difficulty=difficulty,
        language="python",
        tags=tags,
    )
    print("[macgt_single_run] Coding challenge:")
    print(json.dumps(challenge.to_dict(), indent=2, ensure_ascii=False))

    # 3) Bootstrap personas, including aider-based codegen + MACGT team.
    print("\n[macgt_single_run] Bootstrapping personas...")
    bootstrap_default_personas()
    macgt_team = get_persona("macgt_team")
    if macgt_team is None:
        print("[macgt_single_run] ERROR: macgt_team persona is not registered.", file=sys.stderr)
        return 1

    # 4) Send the coding challenge through the MACGT team.
    msg = AgentMessage(
        kind="coding_challenge",
        payload={"challenge": challenge.to_dict()},
        source="macgt_single_run",
        target="macgt_team",
    )
    print("[macgt_single_run] Running MACGT team on challenge...")
    outgoing = macgt_team.tick(msg)

    # 5) Inspect responses and print the macgt_run_result, if any.
    print("\n[macgt_single_run] Outgoing messages from macgt_team:")
    serialized: List[Dict[str, Any]] = []
    macgt_result: Dict[str, Any] | None = None
    for m in outgoing:
        obj = {
            "kind": m.kind,
            "payload": m.payload,
            "source": m.source,
            "target": m.target,
        }
        serialized.append(obj)
        if m.kind == "macgt_run_result" and isinstance(m.payload, dict):
            macgt_result = m.payload

    print(json.dumps(serialized, indent=2, ensure_ascii=False))

    if macgt_result is not None:
        print("\n[macgt_single_run] MACGT run result summary:")
        print(json.dumps(macgt_result, indent=2, ensure_ascii=False))
    else:
        print(
            "\n[macgt_single_run] WARNING: No 'macgt_run_result' message was produced; "
            "see full outgoing payload above.",
            file=sys.stderr,
        )

    print("\n[macgt_single_run] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

