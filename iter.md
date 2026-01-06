iter: 19

- Observed likely SearXNG rate limiting: first query in an iteration succeeds, subsequent ones return 0 results.
- Investigated `keep/tools_for_tools` web search service, which provides a unified `/api/search` endpoint using Bing + other engines with built-in fallbacks and Bing URL decoding.
  - Current mitigation options:
    - Infra: relax/disable SearXNG limiter for this host (or whitelist IP) as per searxng-docker config under `keep/personal/my-searxng` / `keep/searxng-docker`.
    - Code: optionally add a secondary backend (e.g., tools_for_tools HTTP API or another search lib) as a fallback when `searxng_search` repeatedly returns empty results.

- Integrated Bright Data SERP API as a pluggable backend for `WebResearchPersona` with a JSONL cache to reduce duplicate paid queries.
- Mirrored key Bright Data documentation (SERP API, Web Unlocker, Crawl API, datasets, MCP server, proxy manager) into `agent_knowledge/bright_data/*.md` via Firecrawl for local RAG and agent context.
- Implemented `brightdata_unblock_markdown` in `web_tools.py` using the Web Unlocker API (`data_format="markdown"`) plus a `scripts/demo_brightdata_unblock.py` script to verify end-to-end markdown fetch from protected pages.
- Wired `WebResearchPersona` to use a triaged content fetch path for the top search result: Firecrawl markdown first (if configured), then Playwright body text, and finally Bright Data Web Unlocker markdown as a paid fallback when free options fail.
- Updated `firecrawl_fetch_markdown` in `web_tools.py` to use the official Firecrawl v2 SDK (`Firecrawl.scrape(formats=["markdown"])`), matching `scripts/fetch_brightdata_docs.py` and eliminating the 400 Bad Request errors seen during research runs.
- Planning a dedicated “market insight miner” layer over `runs/market_corpus.jsonl` / `runs/market_resources_scored.jsonl` to surface simple, proven, monetizable SaaS/workflow ideas as structured opportunities for the autonomous company.
