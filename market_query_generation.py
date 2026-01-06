from __future__ import annotations

"""Generate new market research queries from scored resources.

Reads `runs/market_resources_scored.jsonl`, picks a handful of high-scoring
items, and asks a local LLM (llama3.2) to propose new web search queries that
explore adjacent but under-explored areas.

Appends the new queries to `runs/market_queries.jsonl` with a simple schema:
  {
    "ts": ...,
    "label": "auto_q1",
    "query": "site:fiverr.com ...",
    "origin": "market_query_generation",
    "from_urls": [...],
  }
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import subprocess



ROOT = Path(__file__).resolve().parent
SCORED_PATH = ROOT / "runs" / "market_resources_scored.jsonl"
QUERIES_PATH = ROOT / "runs" / "market_queries.jsonl"
SCHEMA_PATH = ROOT / "schemas" / "io" / "market_search_queries.json"
JSON_OF_SCHEMA_SCRIPT = ROOT / "x41_bkup" / "openai_json_schemas" / "openai_json_of_schema.sh"


def _iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _select_top_examples(limit: int = 8) -> List[Dict[str, Any]]:
    items = list(_iter_jsonl(SCORED_PATH))
    # Sort by a simple combined score: alignment * novelty
    items.sort(
        key=lambda r: (r.get("alignment_score", 0.0) or 0.0)
        * (r.get("novelty_score", 0.0) or 0.0),
        reverse=True,
    )
    return items[:limit]


def _prompt_for_new_queries(examples: List[Dict[str, Any]], num_queries: int = 6) -> List[str]:
    if not examples:
        return []

    # Build a natural-language instruction for the OpenAI json_of_schema tool.
    lines: List[str] = [
        "You are a market scout for an autonomous software company.",
        "Your goal is to propose web search queries that surface categories of digital",
        "services that are:\n"
        "  (1) mostly online/structured,\n"
        "  (2) repetitive enough to automate,\n"
        "  (3) clearly monetizable.\n",
        "Here are some example resources we already found:",
    ]
    for i, ex in enumerate(examples, start=1):
        lines.append(
            f"- Example {i}: source={ex.get('source')}, url={ex.get('url')}, "
            f"title={ex.get('title')}, alignment={ex.get('alignment_score')}, "
            f"novelty={ex.get('novelty_score')}"
        )

    lines.append(
        f"\nBased on these, instantiate a JSON object that conforms to the "
        "MarketSearchQueryList schema, with the 'queries' array containing "
        f"{num_queries} reasonable, diverse web search queries that can be "
        "sent to a metasearch engine like SearxNG. Focus on automatable, "
        "online digital services (research, data, lead gen, content pipelines, "
        "etc.) and avoid duplicating the exact examples above.\n"
        "Most queries should be general (no site: filters). You may sometimes "
        "use a single site: filter (for example, 'site:example.com') when "
        "clearly appropriate, but do not include more than one site: clause "
        "in a query and avoid obscure or unlikely domains."
    )

    message = "\n".join(lines)

    # Call the OpenAI json_of_schema script to hydrate the schema.
    try:
        result = subprocess.run(
            [
                str(JSON_OF_SCHEMA_SCRIPT),
                "--schema",
                str(SCHEMA_PATH),
                "--message",
                message,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        resp = result.stdout.strip()
    except subprocess.CalledProcessError as exc:
        print(f"[market_query_generation] openai_json_of_schema failed: {exc.stderr}")
        return []

    try:
        data = json.loads(resp)
    except json.JSONDecodeError:
        print("[market_query_generation] Failed to parse JSON from openai_json_of_schema; skipping.")
        return []

    if isinstance(data, dict):
        queries_val = data.get("queries")
        if isinstance(queries_val, list):
            queries: List[str] = []
            for q in queries_val:
                if isinstance(q, (str, int, float)):
                    qs = str(q).strip()
                    if len(qs) > 5:
                        queries.append(qs)
            if queries:
                return queries[:num_queries]

    print("[market_query_generation] Parsed JSON missing 'queries' array; skipping.")
    return []


def generate_and_append_queries(num_queries: int = 6) -> int:
    examples = _select_top_examples()
    queries = _prompt_for_new_queries(examples, num_queries=num_queries)
    if not queries:
        return 0

    QUERIES_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = list(_iter_jsonl(QUERIES_PATH))
    existing_qs = {str(rec.get("query") or "").strip() for rec in existing}
    next_idx = 1 + sum(1 for q in existing if q.get("origin") == "market_query_generation")

    example_urls = [ex.get("url") for ex in examples if ex.get("url")]

    written = 0
    with QUERIES_PATH.open("a", encoding="utf-8") as f:
        for q in queries:
            qs = q.strip()
            if not qs or qs in existing_qs:
                continue
            rec = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "label": f"auto_q{next_idx}",
                "query": qs,
                "origin": "market_query_generation",
                "from_urls": example_urls,
            }
            next_idx += 1
            f.write(json.dumps(rec) + "\n")
            written += 1

    return written


if __name__ == "__main__":
    n = generate_and_append_queries()
    print(json.dumps({"new_queries": n}, indent=2))

