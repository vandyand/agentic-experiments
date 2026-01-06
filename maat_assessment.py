from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from jsonschema import Draft7Validator

from schema_tools import hydrate_schema
from macgt_challenges import CodingChallenge, generate_coding_challenge
from macgt_architecture import TeamGraphRuntime
from macgt_course import TeamDefinition
from agent_persona import (
    bootstrap_default_personas,
    AiderCodegenPersona,
    get_persona,
    register_persona,
)


ROOT = Path(__file__).resolve().parent
ASSESSMENT_SCHEMA_PATH = ROOT / "schemas" / "macgt" / "assessment_report.json"


@dataclass
class MacgtAssessmentReport:
    """Typed wrapper for a MacgtAssessmentReport JSON object."""

    team_id: str
    summary: str
    overall_rating: int
    strengths: List[str]
    weaknesses: List[str]
    recommendations: List[str]
    complexity_profile: Dict[str, Dict[str, Any]]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MacgtAssessmentReport":
        return cls(
            team_id=str(data["team_id"]),
            summary=str(data["summary"]),
            overall_rating=int(data["overall_rating"]),
            strengths=list(data.get("strengths") or []),
            weaknesses=list(data.get("weaknesses") or []),
            recommendations=list(data.get("recommendations") or []),
            complexity_profile=dict(data.get("complexity_profile") or {}),
        )


def _load_assessment_schema() -> Dict[str, Any]:
    with ASSESSMENT_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


_ASSESS_SCHEMA: Dict[str, Any] | None = None
_ASSESS_VALIDATOR: Draft7Validator | None = None


def _get_assessment_validator() -> Draft7Validator:
    global _ASSESS_SCHEMA, _ASSESS_VALIDATOR
    if _ASSESS_VALIDATOR is None:
        _ASSESS_SCHEMA = _load_assessment_schema()
        _ASSESS_VALIDATOR = Draft7Validator(_ASSESS_SCHEMA)
    return _ASSESS_VALIDATOR


def validate_assessment(data: Dict[str, Any]) -> None:
    _get_assessment_validator().validate(data)


def _probe_challenges_for_team(
    team: TeamDefinition,
    probes: List[Tuple[str, str, str, List[str]]],
) -> List[Dict[str, Any]]:
    """Run a MACGT over a small set of probe challenges.

    Each probe is a tuple:
        (complexity_band, short_name, instruction, tags)
    """

    runtime = TeamGraphRuntime(team.config)
    observations: List[Dict[str, Any]] = []

    for band, name, instruction, tags in probes:
        challenge: CodingChallenge = generate_coding_challenge(
            instruction=instruction,
            difficulty="easy" if band == "easy" else ("hard" if band == "hard" else "medium"),
            language="python",
            tags=tags,
        )
        ch_id = challenge.id or challenge.data.get("challenge_id") or name

        result = runtime.run_once(challenge=challenge.to_dict(), challenge_id=ch_id)
        last_msg = result.details.get("last_message") or {}
        payload = last_msg.get("payload") or {}
        success = bool(isinstance(payload, dict) and payload.get("success") is True)

        observations.append(
            {
                "complexity_band": band,
                "challenge_id": ch_id,
                "name": name,
                "instruction": instruction,
                "tags": tags,
                "success": success,
            }
        )

    return observations


def run_maat_assessment(team: TeamDefinition) -> MacgtAssessmentReport:
    """Run MAAT (multi-agent assessment team) over a single MACGT.

    Conceptually, MAAT consists of:
      - A challenge-designer role (gpt-5-nano via CodingChallenge schema)
      - The MACGT under test (TeamGraphRuntime)
      - An analyst role (gpt-5-nano via MacgtAssessmentReport schema)

    This function orchestrates a small battery of probes across easy,
    medium, and hard tasks, then asks gpt-5-nano to synthesize an
    assessment report in strict JSON form.
    """

    # Ensure core personas exist, plus per-team aider personas referenced
    # by this team definition, so TeamGraphRuntime has concrete agents to call.
    bootstrap_default_personas()
    for node in team.config.agents:
        if node.persona_id.startswith("aider_codegen") and get_persona(node.persona_id) is None:
            register_persona(AiderCodegenPersona(node.persona_id))

    probes: List[Tuple[str, str, str, List[str]]] = [
        (
            "easy",
            "sum-array",
            "Design a simple function solve(nums) that returns the sum of all integers in a list. "
            "This should be a straightforward warm-up problem.",
            ["arrays", "basics"],
        ),
        (
            "medium",
            "visible-pairs",
            "Implement visible_pairs(heights) using a monotonic stack to count how many pairs of "
            "towers can see each other, as in the classic skyline problem.",
            ["data-structures", "monotonic-stack"],
        ),
        (
            "hard",
            "weighted-interval",
            "Implement max_weight_non_overlapping(intervals) for the weighted interval scheduling "
            "problem using O(n log n) time, returning the maximum achievable total weight.",
            ["intervals", "dp", "weighted-interval-scheduling"],
        ),
    ]

    obs = _probe_challenges_for_team(team, probes)

    # Aggregate simple success counts by band to feed into the assessment prompt.
    band_stats: Dict[str, Dict[str, Any]] = {}
    for band in ("easy", "medium", "hard"):
        band_obs = [o for o in obs if o["complexity_band"] == band]
        total = len(band_obs)
        ok = sum(1 for o in band_obs if o["success"])
        rate = ok / float(total or 1)
        band_stats[band] = {
            "total": total,
            "successes": ok,
            "success_rate": rate,
        }

    # Build a natural-language description of the observations for the analyst.
    lines: List[str] = []
    lines.append(f"Team under test: {team.id}")
    lines.append("")
    lines.append("Probe results:")
    for o in obs:
        status = "success" if o["success"] else "failure"
        lines.append(
            f"- [{o['complexity_band']}] {o['name']} (challenge_id={o['challenge_id']}): {status}"
        )
    lines.append("")
    lines.append("Aggregated success rates by complexity band:")
    for band in ("easy", "medium", "hard"):
        s = band_stats[band]
        lines.append(
            f"- {band}: {s['successes']}/{s['total']} "
            f"({s['success_rate']:.2f} success rate)"
        )
    obs_text = "\n".join(lines)

    system_prompt = (
        "You are MAAT, a multi-agent assessment team analyzing a MACGT "
        "(multi-agent code generation team).\n"
        "Given the probe results and aggregate stats below, produce a "
        "MacgtAssessmentReport JSON object that:\n"
        "- Summarizes the team's capabilities and limits.\n"
        "- Rates overall strength on a 1–5 scale.\n"
        "- Lists concrete strengths, weaknesses, and recommendations.\n"
        "- Fills a complexity_profile for easy/medium/hard based on the "
        "observed success rates and the nature of the tasks.\n"
        "Return STRICT JSON only, no prose.\n"
    )

    message = f"{system_prompt}\n\nProbe observations:\n{obs_text}\n"

    raw_report = hydrate_schema(ASSESSMENT_SCHEMA_PATH, message)
    validate_assessment(raw_report)
    return MacgtAssessmentReport.from_dict(raw_report)


if __name__ == "__main__":
    # This is a small manual smoke: read the latest team spec from a file
    # if present, otherwise exit with a message.
    from macgt_team_spec import MacgtTeamSpec, team_spec_to_team_definition

    example_spec_path = ROOT / "runs" / "latest_macgt_team_spec.json"
    if not example_spec_path.is_file():
        raise SystemExit(
            f"No {example_spec_path} found. Hydrate a MacgtTeamSpec and write it there first."
        )

    spec_data = json.loads(example_spec_path.read_text(encoding="utf-8"))
    spec = MacgtTeamSpec.from_dict(spec_data)
    team_def = team_spec_to_team_definition(spec)

    report = run_maat_assessment(team_def)
    print(json.dumps(report.__dict__, indent=2))

