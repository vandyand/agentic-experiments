## Autonomous Digital Company – Living Roadmap

This document tracks the evolving architecture and implementation plan for the autonomous, agentic digital company in this repo.

### Phase 0 — Foundations (IN PROGRESS)

- **0.1 Capability specification schema**
  - Define a canonical `CapabilitySpec` JSON Schema for autonomous capabilities.
  - Ensure schemas are generated via `openai_gen_json_schema.sh` and vetted via `openai_schema_vetter.sh`.
  - Provide a Python loader and registry abstraction over capability specs.
- **0.2 Schema tooling wrappers**
  - Add a thin Python wrapper (`schema_tools.py`) over the OpenAI schema scripts.
  - Support both schema generation (gen + vet) and schema hydration into JSON instances.

### Phase 1 — Capability standard library (IN PROGRESS)

- **1.1 Reusable effect summary schemas**
  - Define small, composable effect summary schemas under `schemas/effects/` (e.g., `email_send_effect_summary.json`, `http_call_effect_summary.json`).
  - Use them in capabilities’ `effect_schemas[*].summary_schema` via `$schema_ref`.
  - **Current status:** `email_send_effect_summary.json` implemented and wired into the `send_invoice_email` capability.
- **1.2 Reusable IO (input/output) schemas**
  - Define task-specific IO schemas under `schemas/io/` for common capabilities (e.g., `send_invoice_email_input.json`, `send_invoice_email_output.json`).
  - Point `CapabilitySpec.input_schema` and `output_schema` at these IO schemas using `$schema_ref`.
  - **Current status:** `send_invoice_email_input.json` and `send_invoice_email_output.json` implemented and referenced from the `send_invoice_email` capability.
- **1.3 Example capabilities wired to schemas**
  - Maintain example capability specs under `schemas/examples/` (e.g., `send_invoice_email_capability.json`).
  - Ensure they are loadable via `capabilities.py` and structurally valid against `CapabilitySpec`.
  - **Current status:** `send_invoice_email_capability.json` is wired to the IO/effect schemas and passes validation + loading.

### Phase 2 — Registry, discovery, and binding (IN PROGRESS)

- **2.1 On-disk capability registry**
  - Maintain an index of capability spec files (e.g., `schemas/capabilities/index.json`).
  - Extend `CapabilityRegistry` to load all registered specs from disk.
  - **Current status:** `schemas/capabilities/index.json` created and `CapabilityRegistry.from_index` implemented to load all listed specs.
- **2.2 Node-RED tool integration**
  - Use `x40_schemas/nodered_tool_registry.py` to generate a Node-RED tool registry.
  - Add a simple “binding” helper that proposes Node-RED nodes/flows for a given capability (based on names, tags, descriptions).
  - **Current status:** `basic_flow_tool_registry.json` generated from `node_red/flows/basic_flow.json`, and `node_red_binding.py` implemented to suggest candidate Node-RED tools for each registered capability using a simple string-based scoring heuristic.

### Phase 3 — Company brain and dry-run loops (IN PROGRESS)

- **3.1 Goal → capability planning loop**
  - Use x41 “capitalism” schemas (`opportunity`, `offer_spec`, etc.) to represent business goals and offers.
  - Implement a small orchestrator (e.g., `company_brain.py`) that:
    - Loads opportunities/offers and the capability registry.
    - Chooses capabilities to satisfy a goal (e.g., “send a test invoice email”).
  - **Current status:** `business/offer_send_invoice_saas.json` hydrated from `offer_spec_schema.json` and validated; `company_planner.py` scores capabilities against this OfferSpec and recommends `send_invoice_email` via a simple text-based heuristic.
- **3.2 Schema-based dry runs**
  - For selected capabilities, construct example inputs that validate against their IO schemas.
  - Simulate side-effects by emitting effect summaries that validate against effect summary schemas (no real side-effects yet).
  - **Current status:** `company_brain.py` performs a schema-validated dry run for the `send_invoice_email` capability, including input, output, and effect summary objects.

### Phase 4 — Execution and evaluation (IN PROGRESS)

- **4.1 Real-world execution backends**
  - For `implementation.kind == "node_red"`, execute flows via HTTP and adapt responses to the declared output/effect schemas.
  - Add stubs for other kinds (`docker`, `http_api`, `python_function`) as needed.
  - **Current status:** `executor.py` implements a schema-validated execution path for `implementation.kind == \"python_function\"` (backed by `send_invoice_email_python`) and a configurable HTTP-based backend for `implementation.kind == \"node_red\"` using `node_red_capability_bindings.json` and `NODE_RED_BASE_URL`.
- **4.2 Autonomous evaluation loop**
  - Use existing x41 evaluation harnesses to score capability executions against:
    - Technical success (schema-conformant outputs/effects).
    - Business success (movement of KPIs defined in capitalism schemas).
  - **Current status:** `evaluation.py` selects the best capability for the current OfferSpec, executes it via the executor, and reports a simple `EvaluationResult` containing technical success, a normalized business score, and explanatory notes.

### Phase 5 — Autonomous capability growth

- **5.1 Missing capability detection**
  - When the planner identifies a goal that cannot be served by existing capabilities, generate new `CapabilitySpec` schemas via `schema_tools.gen_vetted_schema`.
- **5.2 Automatic implementation synthesis**
  - Hydrate candidate implementations for new capabilities via `schema_tools.hydrate_schema` and integrate them as Node-RED flows, Python functions, or external services.
  - **Current status:** `capability_growth.py` analyzes the current OfferSpec, detects a missing `send-payment-reminder-email-python` capability from the \"reminder\" signals in the offer text, hydrates a new CapabilitySpec instance via `schema_tools.hydrate_schema`, validates it, registers it in the capability index, and wires it into `executor.py` as a Python-backed implementation.

### Phase 6 — Serviceization and observability (IN PROGRESS)

- **6.1 Service wrapper for planner + executor + evaluator**
  - Expose `company_planner.py`, `executor.execute`, and `evaluation.evaluate_best_capability` via a simple HTTP API (e.g., FastAPI or Flask) so external agents or dashboards can call into the autonomous company brain.
  - **Current status:** `service_api.py` defines a FastAPI app with `/health`, `/plan-for-offer`, `/evaluate-offer`, and `/execute-capability` endpoints, all tested in-process via `TestClient`.
- **6.2 Execution and evaluation logging**
  - Persist all `ExecutionResult` and `EvaluationResult` objects to structured logs (JSONL or SQLite) under `runs/` for later analysis and learning.
  - **Current status:** `logging_utils.py` appends execution and evaluation records to `runs/executions.jsonl` and `runs/evaluations.jsonl` from within the FastAPI service; sample entries have been generated via the TestClient smoke tests.

### Phase 7 — Real Node-RED flows and revenue integration (PLANNED)

- **7.1 Wire real Node-RED flows**
  - Implement concrete Node-RED flows for sending invoice emails and payment reminders using a real email provider and bind them via `node_red_capability_bindings.json`.
- **7.1a External email service integration**
  - **Current status:** `executor.py` now calls the live PragmagEn email HTTP service (`https://pragmagen.xyz/email/send-email`) for the `send_invoice_email_python` capability, mapping the service response into schema-validated output and `email.send` effect summaries.
- **7.2 External revenue/KPI signals**
  - Add capabilities that talk to an external system (e.g., Stripe test mode or a mock ledger) to record payment events and compute simple revenue or MRR metrics feeding back into evaluation.
- **7.2a Local payment ledger integration**
  - **Current status:** `record_payment_event_python_capability.json` plus IO/effect schemas (`record_payment_event_input/output`, `PaymentEventSummary`) and an executor implementation that appends payment events to `runs/payments.jsonl`, returning schema-validated outputs and effect summaries for downstream KPIs.
- **7.2b Revenue metrics API**
  - **Current status:** `revenue_metrics.py` aggregates totals from `runs/payments.jsonl`, `service_api.py` exposes `/revenue-metrics` so external agents can read simple revenue KPIs, and `evaluation.evaluate_best_capability` now annotates results with the current revenue snapshot so business signals are visible in evaluation notes.
- **7.3 Email inbox / unread detection**
  - Add capabilities that call the PragmagEn email service `GET /get-unread-emails` endpoint to retrieve unread messages and surface them to agents.
  - The external endpoint is already live at `https://pragmagen.xyz/email/get-unread-emails?maxResults=20` with `x-api-key: pragmagen-email-service-key`, returning a structured JSON list of unread emails (including ids, from, subject, and pagination via `nextPageToken`).

### Phase 8 — Learning and capability evolution (IN PROGRESS)

- **8.1 Use history to refine capabilities**
  - Analyze logged executions/evaluations to down-rank, refine, or retire capabilities and to propose new variants where performance is weak.
  - **Current status:** `history_analysis.py` computes per-capability stats from `runs/executions.jsonl` and `runs/evaluations.jsonl`, and `evaluation.suggest_capability_improvements` produces ranked performance summaries plus an `underperforming` list.
- **8.2 Automated improvement loop**
  - Periodically run a meta-process that inspects logs, updates capability specs (or generates new ones via `schema_tools.gen_vetted_schema`), and amends the registry to favor higher-performing implementations over time.
  - **Current status:** `improvement_loop.py` runs a single improvement cycle that snapshots ranked stats and suggestions into `runs/improvement_cycles.jsonl`; `service_api.py` exposes `/improvement-suggestions` for external agents to consume history-based guidance.

### Phase 9 — Deal flow and market interface (IN PROGRESS)

- **9.1 Lead/opportunity ingestion**
  - Ingest potential opportunities from external channels (starting with email via the PragmagEn service and the `get-emails-python` capability).
  - Parse or hydrate these into structured offer/opportunity instances (e.g., x41 `OfferSpec`) and persist them under `runs/` for later planning.
  - **Current status:** `deal_flow.py` uses `get-emails-python` plus a guardian classifier (`EmailLeadClassification` via `email_lead_classification.json`) to filter offer-like emails and hydrate them into `OfferSpec` instances, logging results to `runs/offers.jsonl` and guardian decisions to `runs/email_lead_classifications.jsonl`. A follow-on enrichment pass (`offer_enrichment.py`) can read `runs/offers.jsonl` and, where possible, attach global context from Wikidata (industry, HQ, country, inception) via the qEndpoint-backed `wikidata_sparql` helper, writing results to `runs/offers_enriched.jsonl` for downstream planners and evaluators.
- **9.2 Auto-offer + workflow selection**
  - Given new offers, automatically select the most relevant capabilities/workflows (e.g., `autobill_workflow.json`) and stage “proposals” describing what the autonomous company intends to do.
  - **Current status:** `offer_proposals.py` scans `runs/offers.jsonl`, scores capabilities per offer via `company_planner.score_capability_for_offer`, heuristically picks `autobill_workflow.json` when invoice/reminder keywords appear, and appends structured proposal records to `runs/proposals.jsonl`.
- **9.3 Outbound outreach loop**
  - Use existing email capabilities to send initial outreach/offer emails in response to new leads and monitor replies via `get-unread-emails-python`.
  - **Current status:** `outbound_outreach.py` reads `runs/proposals.jsonl` and `runs/offers.jsonl`, builds templated outreach messages to each lead’s email, and logs dry-run outreach plans to `runs/outreach.jsonl`, reusing the `send-invoice-email-python` capability for actual sending when `dry_run=False`.

### Phase 10 — Web research and external knowledge (IN PROGRESS)

- **10.1 Pluggable web search backend**
  - Allow `web_research` personas to switch between local SearxNG and Bright Data SERP API via environment (`WEB_RESEARCH_BACKEND=searxng|brightdata`).
  - Normalize Bright Data SERP responses into the existing `search_results` shape so downstream corpus/logging code continues to work unchanged.
  - Add a small JSONL cache under `runs/brightdata_serp_cache.jsonl` (TTL via `BRIGHTDATA_CACHE_TTL_SECONDS`) to avoid paying twice for identical queries.
  - **Current status:** `brightdata_serp_search` implemented in `web_tools.py`; `WebResearchPersona` in `agent_persona.py` now supports a `brightdata` backend option and uses the cache.
- **10.2 Documentation ingestion for external services**
  - Maintain a local, LLM-ready knowledge base for critical external services (starting with Bright Data) scraped into markdown.
  - Use Firecrawl’s API and Python SDK to mirror key Bright Data docs into `agent_knowledge/bright_data/*.md` for later RAG/context injection.
  - **Current status:** `scripts/fetch_brightdata_docs.py` implemented using Firecrawl v2 SDK; initial Bright Data docs (SERP API, Web Unlocker, Crawl API, datasets, MCP server, proxy manager) are mirrored locally as markdown.

### Phase 10 — Autonomy and scheduling (IN PROGRESS)

- **10.1 Mission controller**
  - Implement a long-running “mission loop” that periodically:
    - Scans for new leads/opportunities.
    - Plans and executes the best workflows.
    - Logs results and triggers the improvement loop.
  - **Current status:** `mission_controller.py` orchestrates a single mission cycle that ingests guardian-filtered email offers, generates proposals, performs rate-limited (default dry-run) outreach, and records both an improvement snapshot and a mission summary in `runs/mission_cycles.jsonl`.
- **10.2 Policy guardrails**
  - Add simple guardrails for execution: rate limits, budget caps, and safety policies before invoking money- or reputation-impacting capabilities.
  - **Current status:** `policy_guardrails.py` computes a per-day outreach budget from `runs/outreach.jsonl`, and `mission_controller.py` uses it to cap `run_outbound_outreach` in each mission cycle (in addition to per-cycle `max_outreach` and default dry-run behavior).

### Phase 11 — External capability marketplace (IN PROGRESS)

- **11.1 Tool discovery**
  - Given a missing or underperforming capability, search external registries (Node-RED nodes, Docker Hub, etc.) and synthesize new `CapabilitySpec` bindings that leverage those tools.
  - **Current status:** `tool_discovery.py` loads a Node-RED-style tool registry (currently `node_red_tool_registry_basic.json`), identifies underperforming capabilities via `evaluation.suggest_capability_improvements`, scores tools against capability names/tags, and logs top suggestions per capability to `runs/tool_discovery.jsonl` as a starting point for automated binding.
- **11.2 Safe sandboxing**
  - Execute new external capabilities in a sandbox workflow and evaluate them using the existing evaluation + KPI metrics before promotion to “production” use.
  - **Current status:** `sandbox_evaluator.py` runs schema-validated sandbox executions for selected capabilities (currently Node-RED-backed `send-invoice-email` and related Python email capabilities), logs outcomes to `runs/sandbox_evals.jsonl`, and cleanly records environment failures (e.g., missing `NODE_RED_BASE_URL`) without impacting the rest of the system, establishing a pattern for testing new external bindings before promotion.

### Phase 12 — Agent personas and communication layer (IN PROGRESS)

- **12.1 Spectate / mutate / dictate agent abstraction**
  - Define a small, schema-friendly abstraction for long-lived agent personas that operate in three phases per “tick”: `spectate` (ingest a single structured message/event), `mutate` (update internal agent state and logs), and `dictate` (emit outbound messages and side-effect intents).
  - Ensure this abstraction is compatible with Ralph Wiggum–style loops: one meaningful item per tick, strong logging/backpressure, and eventual consistency via repeated passes.
- **12.2 HTTP-based agent messaging**
  - Expose personas via a monolithic FastAPI service rather than many microservices, with endpoints such as `/agents/{persona_id}/message` that run exactly one spectate→mutate→dictate cycle per request.
  - Messages are JSON payloads describing both content and routing metadata (source, target, kind), and responses contain any dictated outbound messages; side-effects are executed by existing capability/executor layers.
 - **12.3 R&D-focused personas**
  - Introduce initial research-and-development personas that consume history, tool-discovery, and sandbox logs to propose new opportunities (e.g., “improve capability”, “adopt external tool”, “explore market segment”) as structured messages into the existing `runs/` pipelines.
  - **Current status:** `agent_persona.py` now defines a reusable `AgentPersona` base, a `CapabilityRDPersona` that inspects history- and tool-discovery data to propose capability-improvement opportunities, and an `OverseerPersona` that kicks off R&D sessions and synchronously coordinates with `CapabilityRDPersona`. These personas are exposed via `/agents/{persona_id}/message` in `service_api.py`, with `service_api_smoke.py` extended to validate the agent HTTP pathway. Additional web-aware personas include `WebSearchPersona` (SearxNG search), `BrowserPersona` (generic Playwright tools), `ArxivBrowserPersona` (cs.AI shortcut), and `WebResearchPersona`, which combines SearxNG + Playwright and is now invoked automatically by the overseer at the start of each research session to pull in fresh external context.

- **12.4 External research tools (HTTP + direct Playwright)**
  - Give research-focused personas access to external tools such as web search (e.g., SearxNG) and browser automation (Playwright), prioritizing simple direct HTTP / library integrations while keeping MCP available for more advanced multi-client scenarios.
  - **Current status:** `web_tools.py` integrates SearxNG via direct HTTP and is exposed through the `WebSearchPersona`. `browser_tools.py` defines a JSON-style tool surface (`PLAYWRIGHT_TOOLS`) plus an executor (`execute_playwright_steps_sync`) for core Playwright actions, and these are wrapped by `BrowserPersona`, `ArxivBrowserPersona`, and `WebResearchPersona` so that R&D sessions can perform both search and live-page inspection as part of their normal workflow. The MCP host (`mcp_host/host.py`) still supports stdio and Streamable HTTP transports for experiments with the Playwright MCP server, but first-class agent tooling now uses this simpler JSON-schema + direct-library pattern.

- **12.5 R&D → capability growth + improvement loop integration**
  - Close the loop from R&D findings into concrete capability evolution by piping overseer- and R&D-generated insights into the existing `capability_growth.py` (for synthesizing or updating CapabilitySpecs) and `improvement_loop.py` (for scheduling and logging improvement cycles), so that research sessions can trigger real schema/registry changes rather than remaining advisory only.
  - **Current status:** IN PROGRESS — `rnd_capability_bridge.py` reads recent `rnd_opportunity` messages from `runs/agent_messages.jsonl`, flattens them into `runs/rnd_opportunities_flat.jsonl`, and is invoked from `improvement_loop.run_improvement_cycle()`. As a concrete demo, if an opportunity references the known `send-payment-reminder-email-python` capability, the bridge ensures its spec is synthesized, validated, and registered via `capability_growth.py`, and each improvement snapshot now includes a `rnd_capability_bridge` summary.

- **12.6 R&D-driven mission orchestration hooks**
  - Expose a lightweight path for the mission controller to consult recent R&D outputs (e.g., best new tools, underperforming capabilities, recent web research summaries) before each mission cycle, so that Phases 9–10 can preferentially use improved capabilities and avoid known-bad ones.
  - **Current status:** IN PROGRESS — `mission_controller.run_mission_cycle(..., use_rnd_guidance=True)` now bootstraps personas, sends a `start_research_session` message to the overseer before each mission, and logs a compact summary of overseer outputs (both `rnd_opportunity` and `web_research_results`) into `runs/mission_rnd_sessions.jsonl`. Mission execution still uses fixed parameters for now, but R&D guidance is captured and available for future policy and planning adjustments.

-- **12.4 External research tools (HTTP + MCP)**
  - Give research-focused personas access to external tools such as web search (e.g., SearxNG) and browser automation (Playwright), prioritizing simple direct HTTP / library integrations while keeping MCP available for more advanced multi-client scenarios.
  - **Current status:** `web_tools.py` integrates SearxNG via direct HTTP and is exposed through the `web_search` persona; `browser_tools.py` wraps Playwright in a small helper (`fetch_top_cs_ai_abstract_sync`) and `agent_persona.py` defines an `ArxivBrowserPersona` (`persona_id=\"arxiv_browser\"`) that other agents can call via `/agents/arxiv_browser/message` to fetch the latest cs.AI abstract from arXiv. The MCP host (`mcp_host/host.py`) still supports stdio and Streamable HTTP transports for experiments with the Playwright MCP server, but first-class agent tooling now uses the simpler JSON-schema + direct-library pattern.

### Phase 13 — Knowledge substrates and per-agent memory (IN PROGRESS)

- **13.1 Shared symbolic knowledge graph**
  - Stand up a local, open-source knowledge graph (e.g., Memgraph with a Wikidata/DBpedia-derived subset) as a global, read-mostly fact store for all agents.
  - Expose simple Python accessors and/or capabilities for agents to query entities, relationships, and paths, treating the KG as a symbolic “world model” that complements LLM-style reasoning.
  - **Current status:** IN PROGRESS — `knowledge_graph.py` provides a thin `KnowledgeGraphClient` over Memgraph/Neo4j (entities, neighbors, paths, relationship queries) and `knowledge_graph_demo.py` plus `scripts/seed_test_kg.py` validate local connectivity. The original Wikidata ingest pipeline (`config/kb.yaml`, `scripts/download_wikidata.sh`, `scripts/filter_wikidata_subset.py`, `scripts/import_wikidata_to_memgraph.py`) streams entities and claims directly from the compressed `latest-all.json.gz` dump into Memgraph in bounded batches with a resumable state file, but has proven slow and disk-intensive at full scale. To address this, we now rely primarily on a pre-hydrated Wikidata SPARQL endpoint (qEndpoint in a Docker container) for the **global KG**, which agents access via a generic `wikidata_sparql` tool (`web_tools.py`) and a dedicated `WikidataSparqlPersona` in `agent_persona.py` that validates SPARQL syntax locally (via RDFLib), executes queries against the local qEndpoint, and returns both raw bindings and simplified row-oriented results as `wikidata_sparql_results` messages.
- **13.2 Per-agent vector memory stores**
  - Give each long-lived persona its own lightweight vector memory (per-agent embeddings over conversations, offers, missions, and local notes) for fast semantic recall of recent experiences and preferences.
  - Keep this layer tightly integrated with the spectate/mutate/dictate loop so that **only the mutate phase** reads from and writes to memory, deriving any per-tick context needed for dictate without direct memory access in spectate or dictate.
  - **Current status:** IN PROGRESS — `vector_memory.py` implements a minimal JSONL-backed `VectorMemoryStore` with a deterministic hash-based embedding and cosine similarity search. `MemoryDemoPersona` (registered as `memory_demo` in `agent_persona.py`) demonstrates the pattern: `remember` messages append items to per-persona memory in `mutate`, `recall` messages perform similarity search in `mutate` and cache results, and `dictate` emits `memory_recall_results` without touching the store directly. The `memory_demo.py` script provides an end-to-end sanity check for the vector memory flow before we attach memory to more complex research personas.
- **13.3 Optional per-agent symbolic micro-KGs**
  - For agents that need richer structured reasoning, add a small, RDF- or property-graph-based micro-KG per agent (backed by something like RDFLib) to hold learned rules and agent-specific facts.
  - Use these micro-KGs as the “symbolic core” in a neuro-symbolic pattern: LLMs and heuristics propose updates, while the symbolic layer enforces consistency and supports multi-step reasoning over the agent’s own knowledge.
  - **Current status:** IN PROGRESS — `formal_reasoner.py` introduces a shared RDFLib/OWL-backed formal KB interface (initially targeting a global ontology such as KBpedia), and `FormalReasoningPersona` in `agent_persona.py` exposes this as an `AgentPersona` that accepts `formal_query` messages (`is_a`, `ancestors`, `descendants`, `entails`) and returns structured `formal_result` messages. This establishes the neuro-symbolic “front door” for agents to use micro-KG-style reasoning, even before per-agent micro-KGs are fully materialized.

### Phase 14 — Advanced Bright Data integration (PLANNED)

- **14.1 Web Unlocker markdown fetch**
  - Add a `brightdata_unblock_markdown(url, ...)` helper in `web_tools.py` that calls the Web Unlocker API with `data_format: "markdown"` to return fully-unblocked page content as markdown, using `BRIGHTDATA_API_KEY` and a dedicated unlocker zone.
  - Expose this as a tool for research personas (e.g., `WebResearchPersona`) as a fallback when direct HTTP / Firecrawl fail or when targeting known “hard” domains.
- **14.2 Crawl API–based multi-URL ingestion**
  - Wrap the Crawl API asynchronous workflow in a `brightdata_crawl_urls(...)` helper that can trigger crawls over multiple URLs or domains and return results as markdown / HTML / JSON.
  - Integrate this with the existing `runs/` ingestion pipeline so that agents can request “ingest this docs site / product set” as a single operation, optionally writing outputs to `runs/brightdata_crawls/*.jsonl`.
- **14.3 SERP API engine and format enhancements**
  - Extend `brightdata_serp_search` to support multiple engines (Google, Bing, DuckDuckGo, etc.) and richer output formats (e.g., full parsed JSON, markdown SERP, or organic-only “parsed_light” results) while preserving the current normalized `search_results` shape for common cases.
  - Add configuration knobs (environment variables and/or persona parameters) so agents can trade off speed, cost, and richness per query (e.g., “top-10-only”, “full SERP JSON”, or “markdown for RAG”).
- **14.4 Web Unlocker telemetry and health checks**
  - Implement small helpers that call Web Unlocker’s success-rate endpoints (e.g., `unblocker/success_rate/<domain>`) and surface per-domain reliability statistics into `runs/` for analysis.
  - Feed these statistics into planner / mission controller heuristics so that agents can automatically avoid low-success or expensive domains, favor cached copies, or switch to alternative strategies when Bright Data signals trouble.

- **14.5 Market insight miner over scored web corpus**
  - Build a dedicated multi-agent market research layer on top of the existing `runs/market_corpus.jsonl` / `runs/market_resources_scored.jsonl` pipeline to surface generic, platform-agnostic digital service opportunities as structured artifacts for the autonomous company.
  - **Current status:** IN PROGRESS — `MarketLandscapeMinerPersona` in `agent_persona.py` reads high-scoring records from `runs/market_resources_scored.jsonl`, uses vetted OpenAI JSON schemas (via `schema_tools.gen_vetted_schema` + `schema_tools.hydrate_schema` on top of the `x41_bkup/openai_json_schemas` helpers and gpt-5.* models) to propose generic, platform-agnostic service opportunities, and writes them to `runs/market_opportunities.jsonl` while emitting `market_opportunity` messages via the existing agent message bus. A first demo script (`python -m demos/market_insight_team`) runs a single insight session end-to-end; future work will add downstream experiment-designer personas and tighter integration with capability growth and mission orchestration.

- **14.6 Market opportunity analyst and tool-requirement mapper**
  - Add a follow-on multi-agent workflow that prioritizes the mined opportunities and labels each with the abstract tools required to execute it, so that the autonomous company can see which capabilities are missing or underdeveloped.
  - **Current status:** IN PROGRESS — `MarketOpportunityAnalystPersona` in `agent_persona.py` consumes `market_opportunity` messages from `MarketLandscapeMinerPersona`, calls a separate capability-agnostic `OpportunityToolTaggerPersona` to infer required tools (e.g., data acquisition, automation, communication, analytics, integration building blocks), and uses vetted OpenAI JSON schemas (generated via the `x41_bkup/openai_json_schemas` helpers and hydrated through `schema_tools.hydrate_schema`, backed by gpt-5.* models) to assign both tool-requirement structures and a strict `priority_score` + `rationale` per opportunity. Enriched records are written to `runs/market_opportunities_analyzed.jsonl` while `market_opportunity_analysis` messages flow over the existing agent bus. The `demos/market_insight_team.py` script now orchestrates both personas in a single run, producing a first-pass ranked view of opportunities plus their tool/capability requirements for downstream planning.

- **14.7 Market opportunity portfolio summarizer**
  - Provide a human-readable portfolio view over analyzed opportunities and their inferred tool requirements to guide capability and product planning.
  - **Current status:** IN PROGRESS — `scripts/summarize_market_opportunities.py` reads `runs/market_opportunities_analyzed.jsonl`, filters by a configurable `priority_score` threshold, and prints: overall stats, top tool categories by distinct opportunities, top tools by number of opportunities referencing them (with category, must-have counts, and average complexity), and the top-N opportunities by score with summaries. This gives the autonomous company a concise view of where demand and tooling needs cluster, to inform which capabilities and GTM experiments to prioritize next.