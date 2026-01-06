from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from jsonschema import Draft7Validator

from schema_tools import hydrate_schema


ROOT = Path(__file__).resolve().parent
CHALLENGE_SCHEMA_PATH = ROOT / "schemas" / "macgt" / "coding_challenge.json"


@dataclass
class CodingChallenge:
    """Typed wrapper around the macgt coding challenge schema.

    This is intentionally thin: most downstream code can treat challenges
    as plain dicts, but this wrapper gives us a single validation point
    and a place to hang helpers if needed.
    """

    data: Dict[str, Any]

    @property
    def id(self) -> str:
        return str(self.data.get("challenge_id", ""))

    @property
    def title(self) -> str:
        return str(self.data.get("title", ""))

    @property
    def difficulty(self) -> str:
        return str(self.data.get("difficulty", ""))

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.data)


def _load_challenge_schema() -> Dict[str, Any]:
    if not CHALLENGE_SCHEMA_PATH.is_file():
        raise FileNotFoundError(f"Missing coding challenge schema at {CHALLENGE_SCHEMA_PATH}")
    with CHALLENGE_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


_CHALLENGE_SCHEMA: Dict[str, Any] | None = None
_CHALLENGE_VALIDATOR: Draft7Validator | None = None


def _get_validator() -> Draft7Validator:
    global _CHALLENGE_SCHEMA, _CHALLENGE_VALIDATOR
    if _CHALLENGE_VALIDATOR is None:
        _CHALLENGE_SCHEMA = _load_challenge_schema()
        _CHALLENGE_VALIDATOR = Draft7Validator(_CHALLENGE_SCHEMA)
    return _CHALLENGE_VALIDATOR


def validate_challenge(data: Dict[str, Any]) -> None:
    """Raise jsonschema.ValidationError if the challenge is invalid."""

    validator = _get_validator()
    validator.validate(data)


def generate_coding_challenge(
    instruction: str,
    difficulty: str = "medium",
    language: str = "python",
    tags: List[str] | None = None,
) -> CodingChallenge:
    """Generate a single coding challenge instance via schema hydration.

    This uses the same schema-first pattern as the guardian / offer
    hydration: we feed a natural-language instruction plus a small
    control payload into `hydrate_schema`, which uses a vetted LLM
    backend to instantiate a JSON object matching the challenge schema.
    """

    tags = tags or []

    if difficulty not in ("easy", "medium", "hard"):
        raise ValueError(f"Unsupported difficulty: {difficulty!r}")

    base_instruction = (
        "You are a coding-challenge designer for an autonomous multi-agent code generation lab.\n"
        "Given the instruction below, instantiate a single JSON object that follows the "
        "`MacgtCodingChallenge` schema. The challenge must:\n"
        "- Target the specified programming language.\n"
        "- Use `target_function` as the name of the function students must implement "
        "(typically 'solve').\n"
        "- Provide a concise but precise problem description.\n"
        "- Include starter_code with a function skeleton using the target_function name.\n"
        "- Provide at least 3 test cases, including edge cases where appropriate.\n"
        "- Keep the problem solvable within a few minutes of focused work for the "
        "given difficulty level.\n\n"
        "Avoid referencing any external services or files; challenges should be pure "
        "Python and self-contained.\n\n"
    )

    prompt = (
        f"{base_instruction}"
        f"Difficulty: {difficulty}\n"
        f"Language: {language}\n"
        f"Tags: {', '.join(tags) if tags else '(none)'}\n\n"
        f"High-level instruction:\n{instruction}\n"
    )

    print(
        "[macgt_challenges] Hydrating MacgtCodingChallenge via gpt-5-nano...",
        flush=True,
    )
    raw = hydrate_schema(CHALLENGE_SCHEMA_PATH, prompt)
    print("[macgt_challenges] Hydration complete.", flush=True)
    validate_challenge(raw)
    return CodingChallenge(raw)


__all__ = [
    "CodingChallenge",
    "generate_coding_challenge",
    "validate_challenge",
]

