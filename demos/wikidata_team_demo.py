from __future__ import annotations

"""Small multi-agent demo that uses the Wikidata qEndpoint.

This script wires together:
  - `WikidataSparqlPersona`  (symbolic / structured KB over Wikidata)
  - `WebResearchPersona`     (SearxNG + Playwright web research)

Flow:
  1. Ask Wikidata for a few tech companies and their headquarters.
  2. Pick one company from the results.
  3. Ask the web_research persona to gather recent web context about it.
  4. Print a compact, human-readable summary.

Run from the repo root (with qEndpoint + SearxNG running):

    python -m demos.wikidata_team_demo
"""

from typing import Any, Dict, List

from agent_persona import (
    AgentMessage,
    bootstrap_default_personas,
    get_persona,
)


def _pretty_print_table(rows: List[Dict[str, Any]], max_rows: int = 5) -> None:
    if not rows:
        print("No rows returned.")
        return

    cols = sorted({k for r in rows for k in r.keys()})
    print("Columns:", ", ".join(cols))
    for i, row in enumerate(rows[:max_rows], start=1):
        parts = [f"{c}={row.get(c)!r}" for c in cols]
        print(f"{i:2d}. " + ", ".join(parts))
    if len(rows) > max_rows:
        print(f"... ({len(rows) - max_rows} more rows)")


def run_demo() -> None:
    # Ensure all default personas (including wikidata_sparql + web_research) are registered.
    bootstrap_default_personas()

    wikidata = get_persona("wikidata_sparql")
    web_research = get_persona("web_research")

    if wikidata is None:
        raise RuntimeError("wikidata_sparql persona not registered")
    if web_research is None:
        raise RuntimeError("web_research persona not registered")

    # 1) Ask Wikidata for a few tech companies and their HQs.
    sparql_query = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?company ?companyLabel ?hq ?hqLabel WHERE {
  ?company wdt:P31 wd:Q4830453 .   # business / enterprise
  ?company wdt:P159 ?hq .          # headquarters location
  ?company rdfs:label ?companyLabel .
  ?hq rdfs:label ?hqLabel .
  FILTER (LANG(?companyLabel) = "en")
  FILTER (LANG(?hqLabel) = "en")
}
LIMIT 10
"""

    print("=== Step 1: Querying Wikidata for tech companies + headquarters ===")
    msg = AgentMessage(
        kind="wikidata_sparql",
        payload={"query": sparql_query, "mode": "rows"},
        source="wikidata_team_demo",
        target="wikidata_sparql",
    )
    out = wikidata.tick(msg)
    if not out:
        print("wikidata_sparql persona returned no messages.")
        return

    result_msg = out[0]
    payload = result_msg.payload or {}
    if not payload.get("success"):
        print("Wikidata query failed:", payload.get("error"))
        return

    rows: List[Dict[str, Any]] = payload.get("rows") or []
    _pretty_print_table(rows)

    if not rows:
        print("No companies returned from Wikidata, stopping.")
        return

    # Pick the first company and build a web research query around it.
    top = rows[0]
    company_label = (top.get("companyLabel") or "").strip()
    if not company_label:
        print("Top row missing companyLabel, stopping.")
        return

    print(f"\nSelected company for deeper research: {company_label!r}")

    # 2) Ask web_research persona for live web context about this company.
    research_query = f"{company_label} company overview funding growth"

    print("\n=== Step 2: Running web_research on the selected company ===")
    wr_msg = AgentMessage(
        kind="web_research",
        payload={"query": research_query, "max_results": 3},
        source="wikidata_team_demo",
        target="web_research",
    )
    wr_out = web_research.tick(wr_msg)
    if not wr_out:
        print("web_research persona returned no messages.")
        return

    wr_result = wr_out[0].payload or {}
    if not wr_result.get("success"):
        print("web_research failed:", wr_result.get("error"))
        return

    search_results = wr_result.get("search_results") or []
    top_page = wr_result.get("top_page") or {}

    print("\nTop web search hits:")
    for i, item in enumerate(search_results, start=1):
        print(f"{i:2d}. {item.get('title')!r} — {item.get('url')}")
    if not search_results:
        print("(no search results) ")

    if top_page:
        content = (top_page.get("content") or "").strip()
        snippet = content[:400].replace("\n", " ")
        print("\nSnippet from top page content:")
        print(snippet + ("..." if len(content) > 400 else ""))
    else:
        print("\nNo top page content available.")


if __name__ == "__main__":
    run_demo()

