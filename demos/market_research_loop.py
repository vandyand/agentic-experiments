from __future__ import annotations

"""Run the full market research loop for a given number of iterations.

Each iteration performs:

  1. Generate new search queries from currently scored resources
     (market_query_generation.generate_and_append_queries).
  2. Run the corpus seeder to fetch new pages for those queries
     (demos.market_corpus_seed.main).
  3. Rescore the full corpus for novelty + alignment
     (market_scoring.score_corpus).

Usage:

    . .venv/bin/activate
    python -m demos.market_research_loop --iterations 3

The loop starts from the query-generation step so that, once you have some
initial scored resources, it immediately proposes new directions to explore.
On the very first run (if no scored data or dynamic queries exist yet), the
seed script will fall back to its built-in starter queries.
"""

import argparse

from market_scoring import score_corpus
from market_query_generation import generate_and_append_queries
from demos import market_corpus_seed


def run_loop(iterations: int) -> None:
    for i in range(1, iterations + 1):
        print(f"\n=== Market research iteration {i}/{iterations} ===")

        # 1) Generate new queries from current scored resources (if any).
        new_q = generate_and_append_queries()
        print(f"[loop] Generated {new_q} new queries (appended to runs/market_queries.jsonl).")

        # 2) Seed corpus with web_research for all available queries.
        print("[loop] Running market_corpus_seed to fetch new resources ...")
        market_corpus_seed.main()

        # 3) Rescore the corpus incrementally for novelty + alignment.
        print("[loop] Scoring newly added corpus items for novelty and alignment ...")
        scored = score_corpus(incremental=True)
        print(f"[loop] Scored {scored} new corpus items into runs/market_resources_scored.jsonl.")

    print("\n[loop] Done.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run iterative market research loop.")
    parser.add_argument(
        "--iterations",
        type=int,
        default=1,
        help="Number of loop iterations to run (default: 1).",
    )
    args = parser.parse_args()
    run_loop(args.iterations)


if __name__ == "__main__":
    main()

