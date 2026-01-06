import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from deal_flow import ingest_offers_from_email
from improvement_loop import run_improvement_cycle
from offer_proposals import propose_for_all_offers
from outbound_outreach import run_outbound_outreach
from policy_guardrails import remaining_outreach_budget

from agent_persona import AgentMessage, bootstrap_default_personas, get_persona


ROOT = Path(__file__).resolve().parent


@dataclass
class MissionCycleResult:
    ingested_offers: int
    proposals_written: int
    outreach_attempts: int
    improvement_snapshot_ts: str


def run_mission_cycle(
    email_query: str = "invoice OR billing OR subscription",
    max_email_fetch: int = 5,
    max_outreach: int = 1,
    dry_run_outreach: bool = True,
    use_rnd_guidance: bool = True,
) -> MissionCycleResult:
    """Run a single mission cycle with simple guardrails.

    Steps:
    1. Ingest offer-like emails via guardian-filtered deal_flow.
    2. Generate/update proposals for all offers.
    3. Perform (dry-run) outbound outreach for a limited number of leads.
    4. Run the improvement loop over executions/evaluations history.
    """
    # Optional Phase 12.6: run a quick overseer-led research session before the mission.
    if use_rnd_guidance:
        try:
            bootstrap_default_personas()
            overseer = get_persona("overseer")
            if overseer is not None:
                pre_msg = AgentMessage(
                    kind="start_research_session",
                    payload={"focus": "capabilities_before_mission"},
                    source="mission_controller",
                    target="overseer",
                )
                overseer_outgoing = overseer.tick(pre_msg)

                # Log a compact summary of the overseer outputs for this mission cycle.
                rnd_log_path = ROOT / "runs" / "mission_rnd_sessions.jsonl"
                rnd_log_path.parent.mkdir(parents=True, exist_ok=True)
                with rnd_log_path.open("a", encoding="utf-8") as f:
                    f.write(
                        json.dumps(
                            {
                                "ts": datetime.now(timezone.utc).isoformat(),
                                "email_query": email_query,
                                "max_email_fetch": max_email_fetch,
                                "outgoing": [
                                    {
                                        "kind": m.kind,
                                        "source": m.source,
                                        "target": m.target,
                                    }
                                    for m in overseer_outgoing
                                ],
                            }
                        )
                        + "\n"
                    )
        except Exception:
            # R&D guidance is best-effort; mission cycle should still proceed if it fails.
            pass

    # 1) Ingest new offers from email (guardian already filters).
    ingested = ingest_offers_from_email(q=email_query, max_results=max_email_fetch)

    # 2) Generate proposals for all known offers.
    proposals = propose_for_all_offers()

    # 3) Outbound outreach with rate limit and dry-run by default.
    #    Apply daily outreach budget in addition to per-cycle max_outreach.
    daily_budget = remaining_outreach_budget(max_per_day=max_outreach)
    effective_max_outreach = min(max_outreach, daily_budget)
    outreach_attempts = 0
    if effective_max_outreach > 0:
        outreach_attempts = run_outbound_outreach(max_sends=effective_max_outreach, dry_run=dry_run_outreach)

    # 4) Improvement loop snapshot.
    improvement_snapshot = run_improvement_cycle()
    improvement_ts = str(improvement_snapshot.get("ts", datetime.now(timezone.utc).isoformat()))

    result = MissionCycleResult(
        ingested_offers=ingested,
        proposals_written=proposals,
        outreach_attempts=outreach_attempts,
        improvement_snapshot_ts=improvement_ts,
    )

    # Persist mission cycle summary.
    mission_log_path = ROOT / "runs" / "mission_cycles.jsonl"
    mission_log_path.parent.mkdir(parents=True, exist_ok=True)
    with mission_log_path.open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "email_query": email_query,
                    "max_email_fetch": max_email_fetch,
                    "max_outreach": max_outreach,
                    "daily_outreach_budget": daily_budget,
                    "effective_max_outreach": effective_max_outreach,
                    "dry_run_outreach": dry_run_outreach,
                    "ingested_offers": ingested,
                    "proposals_written": proposals,
                    "outreach_attempts": outreach_attempts,
                    "improvement_snapshot_ts": improvement_ts,
                }
            )
            + "\n"
        )

    return result


if __name__ == "__main__":
    res = run_mission_cycle()
    print(
        json.dumps(
            {
                "ingested_offers": res.ingested_offers,
                "proposals_written": res.proposals_written,
                "outreach_attempts": res.outreach_attempts,
                "improvement_snapshot_ts": res.improvement_snapshot_ts,
            },
            indent=2,
        )
    )

