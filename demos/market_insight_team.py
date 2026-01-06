from __future__ import annotations

"""Run a single market insight session over the scored web corpus.

This script instantiates the MarketLandscapeMinerPersona, triggers a
`start_market_insight_run` tick, and prints a brief summary of the
opportunities it discovered.

Usage (from repo root):

    . .venv/bin/activate
    python -m demos.market_insight_team --max-opportunities 40
"""

from pathlib import Path
from typing import List
import argparse

from agent_persona import (
    AgentMessage,
    MarketLandscapeMinerPersona,
    MarketOpportunityAnalystPersona,
    register_persona,
)


ROOT = Path(__file__).resolve().parent.parent


def run_market_insight_session(max_opportunities: int = 40) -> List[AgentMessage]:
    """Run a single market insight session and return emitted messages."""

    miner = MarketLandscapeMinerPersona(max_examples=max_opportunities)
    analyst = MarketOpportunityAnalystPersona()
    register_persona(miner)
    register_persona(analyst)

    print("[market_insight_team] Starting market insight session...")

    start_msg = AgentMessage(
        kind="start_market_insight_run",
        payload={"focus": "market_insights"},
        source="market_insight_runner",
        target="market_landscape_miner",
    )

    outgoing: List[AgentMessage] = []

    # First tick: landscape miner proposes opportunities.
    print("[market_insight_team] Running MarketLandscapeMinerPersona.tick(...)")
    miner_out = miner.tick(start_msg)
    outgoing.extend(miner_out)

    print(f"[market_insight_team] Miner emitted {len(miner_out)} messages; passing market_opportunity messages to analyst")

    # Second stage: analyst consumes each market_opportunity and produces analyses.
    for msg in miner_out:
        if msg.kind != "market_opportunity":
            continue
        print(f"[market_insight_team] Running MarketOpportunityAnalystPersona.tick(...) for opportunity id={msg.payload.get('id')}")
        analysis_out = analyst.tick(msg)
        outgoing.extend(analysis_out)

    return outgoing


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the market insight team over the scored corpus.")
    parser.add_argument(
        "--max-opportunities",
        type=int,
        default=40,
        help="Maximum number of scored corpus examples to condition the opportunity miner on (default: 40).",
    )
    args = parser.parse_args()

    outgoing = run_market_insight_session(max_opportunities=args.max_opportunities)
    print(f"[market_insight_team] Completed session; emitted {len(outgoing)} outbound messages.")

    opp_msgs = [m for m in outgoing if m.kind == "market_opportunity"]
    ana_msgs = [m for m in outgoing if m.kind == "market_opportunity_analysis"]
    print(f"[market_insight_team] market_opportunity messages: {len(opp_msgs)}")
    print(f"[market_insight_team] market_opportunity_analysis messages: {len(ana_msgs)}")

    if opp_msgs:
        print("\nTop raw opportunities:")
        for i, m in enumerate(opp_msgs[:5], start=1):
            payload = m.payload or {}
            summary = str(payload.get("summary") or "").strip()
            oid = str(payload.get("id") or "").strip()
            print(f"  {i}. {oid}: {summary}")

    if ana_msgs:
        print("\nAnalyzed opportunities (with priority scores):")
        for i, m in enumerate(ana_msgs[:5], start=1):
            payload = m.payload or {}
            oid = str(payload.get("opportunity_id") or "").strip()
            score = payload.get("priority_score")
            summary = str(payload.get("summary") or "").strip()
            print(f"  {i}. {oid}: score={score:.2f} | {summary}")


if __name__ == "__main__":
    main()

