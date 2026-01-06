from __future__ import annotations

"""Seed the market research corpus using existing web_research persona.

This is a first, intentionally simple crawler:
  - It asks the web_research persona to explore a few marketplace- and
    automation-related queries.
  - It logs search results and optional top-page content into
    `runs/market_corpus.jsonl` via `market_corpus.log_corpus_item`.

You can run it ad hoc to start populating the corpus:

    . .venv/bin/activate
    python -m demos.market_corpus_seed
"""

from typing import Any, Dict, Iterable, List

from pathlib import Path
import json

from agent_persona import AgentMessage, bootstrap_default_personas, get_persona
from market_corpus import log_corpus_item


ROOT = Path(__file__).resolve().parent
MARKET_QUERIES_STATE = ROOT / "runs" / "market_queries_state.json"


QUERIES: List[Dict[str, Any]] = [
    # Built-in seed queries; new ones can be added via runs/market_queries.jsonl.
    {
        "label": "fiverr_automation",
        "query": "site:fiverr.com \"automation\" services recurrent online tasks",
    },
    {
        "label": "upwork_automation",
        "query": "site:upwork.com \"automation\" \"virtual assistant\" recurring tasks",
    },
    {
        "label": "lead_research_gigs",
        "query": "fiverr lead research B2B contact list building",
    },
    {
        "label": "market_research_gigs",
        "query": "fiverr market research competitor analysis online",
    },
]


def _iter_jsonl(path) -> Iterable[Dict[str, Any]]:
    try:
        p = Path(path)
        if not p.is_file():
            return []
        with p.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue
    except Exception:
        return []


def _load_query_state() -> int:
    """Return the last consumed query index (0-based) from state file, or -1."""

    if not MARKET_QUERIES_STATE.is_file():
        return -1
    try:
        with MARKET_QUERIES_STATE.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return int(data.get("last_used_index", -1))
    except Exception:
        return -1


def _save_query_state(last_used_index: int) -> None:
    MARKET_QUERIES_STATE.parent.mkdir(parents=True, exist_ok=True)
    with MARKET_QUERIES_STATE.open("w", encoding="utf-8") as f:
        json.dump({"last_used_index": int(last_used_index)}, f)


def main() -> None:
    bootstrap_default_personas()
    web_research = get_persona("web_research")
    if web_research is None:
        raise SystemExit("web_research persona not registered")

    # Prefer dynamically generated queries once they exist; otherwise fall back
    # to the built-in seeds for the very first iteration. Track which queries
    # have already been consumed so we don't run the same query repeatedly
    # across loop runs.
    last_used_index = _load_query_state()
    dynamic_specs: List[Dict[str, Any]] = []
    seen_queries: set[str] = set()
    max_index_used = last_used_index

    for idx, rec in enumerate(_iter_jsonl("runs/market_queries.jsonl")):
        # Skip any queries we've already consumed in previous runs.
        if idx <= last_used_index:
            continue
        q = str(rec.get("query") or "").strip()
        if not q:
            max_index_used = max(max_index_used, idx)
            continue
        # Skip obviously malformed "queries" that are actually JSON schemas or
        # other machine-generated blobs rather than real search queries.
        if q.startswith("{") and '"type"' in q and '"properties"' in q:
            max_index_used = max(max_index_used, idx)
            continue
        if q in seen_queries:
            max_index_used = max(max_index_used, idx)
            continue
        label = str(rec.get("label") or "auto_query")
        dynamic_specs.append({"label": label, "query": q})
        seen_queries.add(q)
        max_index_used = max(max_index_used, idx)

    if dynamic_specs:
        all_specs = dynamic_specs
        # Persist how far we've consumed queries so future runs only see new ones.
        _save_query_state(max_index_used)
    else:
        # No new dynamic queries; only use the built-in seeds if we've never
        # consumed any queries before. Otherwise, there is nothing new to fetch.
        if last_used_index >= 0:
            print("[market_corpus_seed] No new queries to run; skipping fetch.")
            print("[market_corpus_seed] (Clear runs/market_queries_state.json to re-run all queries.)")
            return
        all_specs = QUERIES

    for spec in all_specs:
        q_label = spec["label"]
        q = spec["query"]
        print(f"[market_corpus_seed] Query label={q_label!r} query={q!r}")
        msg = AgentMessage(
            kind="web_research",
            payload={"query": q, "max_results": 5},
            source="market_corpus_seed",
            target="web_research",
        )
        outgoing = web_research.tick(msg)
        if not outgoing:
            print("  -> no outgoing messages from web_research")
            continue
        result = outgoing[0].payload or {}
        if not result.get("success"):
            print(f"  -> web_research reported failure: {result.get('error')}")
            continue

        search_results = result.get("search_results") or []
        top_page = result.get("top_page") or {}

        print(
            f"  -> got {len(search_results)} search_results, "
            f"top_page={'yes' if top_page else 'no'}",
        )

        # Log each search result as a separate corpus item.
        for item in search_results:
            log_corpus_item(
                source="web_research",
                kind="search_result",
                url=item.get("url") or None,
                title=item.get("title") or None,
                extracted_text=item.get("content") or None,
                context={
                    "query_label": q_label,
                    "original_query": q,
                },
            )

        # Also log the scraped top page content, if available.
        if top_page:
            log_corpus_item(
                source="web_research",
                kind="top_page",
                url=top_page.get("url") or None,
                extracted_text=(top_page.get("content") or "").strip() or None,
                context={
                    "query_label": q_label,
                    "original_query": q,
                },
            )

    print("[market_corpus_seed] Done.")


if __name__ == "__main__":
    main()

