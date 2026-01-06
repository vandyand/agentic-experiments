from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from concurrent.futures import ThreadPoolExecutor
import threading

from agent_persona import (
    AgentMessage,
    bootstrap_default_personas,
    AiderCodegenPersona,
    get_persona,
    register_persona,
)
from macgt_architecture import (
    AgentNodeConfig,
    EdgeConfig,
    TeamGraphConfig,
    TeamGraphRuntime,
)
from macgt_challenges import CodingChallenge, generate_coding_challenge


ROOT = Path(__file__).resolve().parent


@dataclass
class TeamDefinition:
    """Metadata wrapper around a TeamGraphConfig."""

    id: str
    config: TeamGraphConfig
    description: str = ""


@dataclass
class TeamCourseStats:
    """Aggregate statistics for a single team over a course."""

    team_id: str
    attempts: int = 0
    successes: int = 0
    challenge_scores: Dict[str, float] = field(default_factory=dict)

    @property
    def avg_score(self) -> float:
        if not self.challenge_scores:
            return 0.0
        return sum(self.challenge_scores.values()) / float(len(self.challenge_scores))


def _default_teams() -> List[TeamDefinition]:
    """Define a small population of MACGTs with different instructions."""

    base = AgentNodeConfig(
        id="codegen",
        persona_id="aider_codegen_default",
        role="primary-codegen",
        params={},
    )

    concise = AgentNodeConfig(
        id="codegen",
        persona_id="aider_codegen_concise",
        role="primary-codegen",
        params={
            "extra_instructions": (
                "Write concise, idiomatic Python 3.\n"
                "- Prefer O(n) time and O(1) extra space when the challenge requests it.\n"
                "- Avoid unnecessary nested loops; use prefix sums or two-pass scans where appropriate.\n"
                "- Keep the solution under ~40 lines of code."
            )
        },
    )

    commented = AgentNodeConfig(
        id="codegen",
        persona_id="aider_codegen_commented",
        role="primary-codegen",
        params={
            "extra_instructions": (
                "Write clear, well-documented Python 3.\n"
                "- Include a short docstring and inline comments explaining key steps.\n"
                "- Favour readability and explicit variable names over clever tricks."
            )
        },
    )

    teams = [
        TeamDefinition(
            id="macgt_default",
            config=TeamGraphConfig(
                id="macgt_default",
                agents=[base],
                edges=[],
                metadata={"kind": "single-node", "style": "baseline"},
            ),
            description="Baseline MACGT using default aider codegen persona.",
        ),
        TeamDefinition(
            id="macgt_concise",
            config=TeamGraphConfig(
                id="macgt_concise",
                agents=[concise],
                edges=[],
                metadata={"kind": "single-node", "style": "concise"},
            ),
            description="MACGT that nudges aider toward concise, efficient solutions.",
        ),
        TeamDefinition(
            id="macgt_commented",
            config=TeamGraphConfig(
                id="macgt_commented",
                agents=[commented],
                edges=[],
                metadata={"kind": "single-node", "style": "commented"},
            ),
            description="MACGT that nudges aider toward heavily commented, readable code.",
        ),
    ]
    return teams


def _default_course() -> List[CodingChallenge]:
    """Generate a small course of coding challenges via schema hydration.

    We keep the course small to limit cost while still spanning a few
    distinct problem types.
    """

    briefs = [
        (
            "Design a function that takes a list of integers and returns the "
            "length of the longest contiguous subarray whose sum is divisible "
            "by a given positive integer k.",
            ["arrays", "prefix-sums", "modulo"],
        ),
        (
            "Implement a function visible_pairs(heights) that counts how many "
            "pairs of towers can see each other in a line, where two towers "
            "i < j see each other if no tower between them is taller than the "
            "shorter of the two.",
            ["data-structures", "monotonic-stack", "algorithm"],
        ),
        (
            "Implement a function max_weight_non_overlapping(intervals) that "
            "solves the classic weighted interval scheduling problem using "
            "O(n log n) time, returning the maximum achievable total weight.",
            ["intervals", "dp", "weighted-interval-scheduling"],
        ),
    ]

    challenges: List[CodingChallenge] = []
    print("[macgt_course] Generating default course challenges...", flush=True)
    for idx, (instruction, tags) in enumerate(briefs, start=1):
        print(f"[macgt_course]  - Challenge {idx}/{len(briefs)}", flush=True)
        ch = generate_coding_challenge(
            instruction=instruction,
            difficulty="medium",
            language="python",
            tags=tags,
        )
        if not ch.id:
            # Ensure a stable id if the hydrated object did not set one.
            ch.data["challenge_id"] = f"macgt-course-{idx}"
        challenges.append(ch)
    return challenges


def run_course(
    teams: List[TeamDefinition] | None = None,
    challenges: List[CodingChallenge] | None = None,
    verbose: bool = False,
    parallel_tasks: bool = False,
) -> Dict[str, Any]:
    """Run a course of challenges across many MACGTs and score them.

    Current scoring:
    - For each (team, challenge), we look at the final `codegen_result`:
      - success=True -> per-challenge score 1.0
      - success=False or missing -> per-challenge score 0.0
    - Aggregate stats are the mean of per-challenge scores plus raw counts.

    In future iterations we can extend this to actually execute the
    generated code against the challenge's tests.
    """

    bootstrap_default_personas()

    teams = teams or _default_teams()
    challenges = challenges or _default_course()

    # Ensure each MACGT has its own aider persona instance to avoid shared
    # mutable state when we run teams in parallel. When parallel_tasks=True,
    # additional per-challenge personas will be created on demand.
    if not parallel_tasks:
        for team in teams:
            for node in team.config.agents:
                if node.persona_id.startswith("aider_codegen_") and get_persona(node.persona_id) is None:
                    register_persona(AiderCodegenPersona(node.persona_id))

    total_teams = len(teams)
    total_challenges = len(challenges)
    total_runs = max(1, total_teams * total_challenges)
    current_run = 0

    print(
        f"[macgt_course] Starting course run with {total_teams} teams and "
        f"{total_challenges} challenges ({total_runs} total runs)...",
        flush=True,
    )

    stats_by_team: Dict[str, TeamCourseStats] = {
        t.id: TeamCourseStats(team_id=t.id) for t in teams
    }

    runs_log: Path = ROOT / "runs" / "macgt_course_runs.jsonl"
    runs_log.parent.mkdir(parents=True, exist_ok=True)

    progress_lock = threading.Lock()
    log_lock = threading.Lock()

    def _update_progress(team_id: str, ch_idx: int) -> None:
        nonlocal current_run
        if not verbose:
            return
        with progress_lock:
            current_run += 1
            pct = current_run * 100.0 / float(total_runs)
            bar_width = 30
            filled = int(bar_width * pct / 100.0)
            bar = "=" * filled + " " * (bar_width - filled)
            msg = (
                f"\r[macgt_course] [{bar}] "
                f"{current_run}/{total_runs} "
                f"({pct:5.1f}%) "
                f"team={team_id} "
                f"challenge={ch_idx}/{total_challenges}"
            )
            print(msg, end="", flush=True)

    def _run_team(team: TeamDefinition) -> None:
        runtime = TeamGraphRuntime(team.config)
        team_stats = stats_by_team[team.id]

        for ch_idx, ch in enumerate(challenges, start=1):
            ch_id = ch.id or ch.data.get("challenge_id") or "unknown"
            team_stats.attempts += 1

            result = runtime.run_once(challenge=ch.to_dict(), challenge_id=ch_id)

            # Extract a simple technical-success score from the last message, if any.
            score = 0.0
            last_msg = result.details.get("last_message") or {}
            payload = last_msg.get("payload") or {}
            if isinstance(payload, dict) and payload.get("success") is True:
                score = 1.0
                team_stats.successes += 1
            team_stats.challenge_scores[ch_id] = score

            # Append a detailed run record for offline analysis.
            record = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "team_id": team.id,
                "team_metadata": team.config.metadata,
                "challenge_id": ch_id,
                "challenge": ch.to_dict(),
                "team_result": result.to_json(),
                "score": score,
            }
            with log_lock:
                with runs_log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record) + "\n")

            _update_progress(team.id, ch_idx)

    def _run_job(job: tuple[int, TeamDefinition, int, CodingChallenge]) -> None:
        team_idx, team, ch_idx, ch = job
        # Derive a per-job persona id to avoid shared mutable state when
        # parallelizing across tasks.
        job_agents: List[AgentNodeConfig] = []
        for node in team.config.agents:
            persona_id = node.persona_id
            if persona_id.startswith("aider_codegen_"):
                persona_id = f"{persona_id}__c{ch_idx}"
                if get_persona(persona_id) is None:
                    register_persona(AiderCodegenPersona(persona_id))
            job_agents.append(
                AgentNodeConfig(
                    id=node.id,
                    persona_id=persona_id,
                    role=node.role,
                    params=dict(node.params),
                )
            )
        job_cfg = TeamGraphConfig(
            id=f"{team.config.id}__c{ch_idx}",
            agents=job_agents,
            edges=list(team.config.edges),
            metadata=dict(team.config.metadata),
        )
        runtime = TeamGraphRuntime(job_cfg)
        team_stats = stats_by_team[team.id]

        ch_id = ch.id or ch.data.get("challenge_id") or "unknown"
        team_stats.attempts += 1

        result = runtime.run_once(challenge=ch.to_dict(), challenge_id=ch_id)

        score = 0.0
        last_msg = result.details.get("last_message") or {}
        payload = last_msg.get("payload") or {}
        if isinstance(payload, dict) and payload.get("success") is True:
            score = 1.0
            team_stats.successes += 1
        team_stats.challenge_scores[ch_id] = score

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "team_id": team.id,
            "team_metadata": team.config.metadata,
            "challenge_id": ch_id,
            "challenge": ch.to_dict(),
            "team_result": result.to_json(),
            "score": score,
        }
        with log_lock:
            with runs_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")

        _update_progress(team.id, ch_idx)

    if parallel_tasks:
        # Parallelize across all (team, challenge) pairs.
        jobs: List[tuple[int, TeamDefinition, int, CodingChallenge]] = []
        for ti, team in enumerate(teams, start=1):
            for ci, ch in enumerate(challenges, start=1):
                jobs.append((ti, team, ci, ch))
        with ThreadPoolExecutor(max_workers=total_runs or 1) as executor:
            list(executor.map(_run_job, jobs))
    else:
        # Parallelize across teams only; challenges per team run sequentially.
        with ThreadPoolExecutor(max_workers=total_teams or 1) as executor:
            list(executor.map(_run_team, teams))

    if verbose:
        print()  # newline after progress bar

    summary = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "teams": [
            {
                "team_id": s.team_id,
                "attempts": s.attempts,
                "successes": s.successes,
                "avg_score": s.avg_score,
                "challenge_scores": s.challenge_scores,
            }
            for s in stats_by_team.values()
        ],
    }
    return summary


if __name__ == "__main__":
    result = run_course()
    print(json.dumps(result, indent=2))

