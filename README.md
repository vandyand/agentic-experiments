# Agents Monorepo

This repository contains two tightly related pillars:

1. **Automator** – a schema-driven, locally runnable LLM workflow engine.
2. **Autonomous Digital Company** – a capability-based “company brain” with agents, knowledge stack, and mission controller.

Both are designed to run **fully locally** (WSL/Linux), with clear JSON/YAML schemas and strong emphasis on reliability, observability, and safety.

---

## 1. Dev Setup

Prereqs:

- Python **3.12+**
- Git, make, standard build tools
- Optional but recommended:
  - `jq` (`sudo apt-get install -y jq`)
  - `docker` (for Memgraph / Wikidata / SearxNG, if you choose to run them)
  - `aider` CLI (for automator action synthesis)

Create a single virtual environment at repo root:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Environment variables commonly used:

- **LLM / tooling**
  - `OPENROUTER_API_KEY` or `OPENAI_API_KEY` (automator + schema tools + some personas)
- **Web research**
  - `WEB_RESEARCH_BACKEND=searxng|brightdata`
  - `SEARXNG_BASE_URL`, `BRIGHTDATA_API_KEY`, `BRIGHTDATA_UNLOCKER_ZONE` (optional)
- **Knowledge stack**
  - `FORMAL_KB_PATH` (overrides `config/kb.yaml` formal KB path)
  - `MEMGRAPH_URI`, `MEMGRAPH_USERNAME`, `MEMGRAPH_PASSWORD`
  - `VECTOR_BACKEND`, `VECTOR_GLOBAL_PATH`, `VECTOR_PER_AGENT_PATH`
- **Email / payments demo**
  - `EMAIL_SERVICE_URL` (defaults to `https://pragmagen.xyz/email`)
  - `EMAIL_SERVICE_API_KEY` (defaults to a demo key for local experiments)
- **Node-RED integration**
  - `NODE_RED_BASE_URL` (for capabilities with `implementation.kind == "node_red"`)

See `DEV.md` for a concise cheat sheet of common commands.

---

## 2. Automator – Schema-Driven Workflow Engine

Automator lives entirely under the `automator/` directory and can be treated as a self-contained project.

Key ideas:

- **IR (Intermediate Representation)** – minimal DAG schema for workflows (`kind: process`, `nodes`, `metadata`), defined in `automator/schemas/ir.v1.json`.
- **Actions** – typed operations such as `plugin.http.get`, `plugin.files.write`, `plugin.transform.slugify`, etc.
  - Contracts live in `automator/registry/*.json`.
  - Python handlers live in `automator/actions/*.py`.
- **Runner** – deterministic engine (`automator/runner.py`) that:
  - Validates node inputs/outputs against registry schemas.
  - Resolves `$ref` bindings (JSONPath) into prior node outputs.
  - Supports retries, timeouts, RBAC-style permissions, and schema drift detection.
- **Agents / tools** – planner, refiner, schema agent, auto-synthesizer, etc. under `automator/tools/`.

### 2.1 Quick Start

From repo root (after activating `.venv`):

```bash
# Validate, dry-run, and run a sample workflow
.venv/bin/python automator/automator validate automator/examples/arxiv-search.yaml
.venv/bin/python automator/automator dry-run automator/examples/arxiv-search.yaml
.venv/bin/python automator/automator run automator/examples/arxiv-search.yaml

# Run all example workflows (validate + dry-run)
.venv/bin/python automator/automator test-examples
```

Interactive planning and refinement:

```bash
# Plan a new workflow using a local Ollama model (optional)
.venv/bin/python automator/automator plan \
  --interactive \
  --out-ir automator/runs/plan.yaml \
  --format yaml

# Refine a workflow to valid + compliant (requires aider + API key)
.venv/bin/python automator/automator refine \
  automator/examples/arxiv-search.yaml \
  --goal-doc .automator/goals/latest.md \
  --spec automator/examples/arxiv-search.spec.json
```

Autonomous action synthesis:

```bash
# Queue an idea (or let refine append unknown actions automatically)
.venv/bin/python automator/automator backlog-actions add \
  plugin.transform slugify \
  --rationale "Turn text into URL-safe slug"

# Synthesize schemas + implementation + test workflow (uses aider)
.venv/bin/python automator/automator auto-synth-action \
  --from-backlog \
  --engine aider \
  --max-iters 3
```

More details:

- `automator/README.md` – orientation and CLI reference.
- `automator/docs/architecture.md` – full architecture.
- `automator/docs/workflows.md` – IR schema and `$ref` binding.
- `automator/docs/actions.md` – registry, handlers, synthesis pipeline.

---

## 3. Autonomous Digital Company Stack

The rest of the repo implements an “autonomous digital company” on top of a **schema-first capability registry** and a **knowledge stack**.

### 3.1 Capabilities, Schemas, and Executor

Core modules:

- `capabilities.py` – `CapabilitySpec` dataclass and `CapabilityRegistry` that loads capability specs from `schemas/capabilities/index.json`.
- `schemas/` – JSON Schemas for:
  - Capability specs (`schemas/capability_spec_schema.json`).
  - Effect summaries (`schemas/effects/*.json`).
  - IO shapes (`schemas/io/*.json`).
  - Example capabilities (`schemas/examples/*.json`).
  - Higher-level structures (Kaggle, MACGT, MAPTST, formal KB, etc.).
- `executor.py` – schema-validated execution engine:
  - Validates inputs, outputs, and effect summaries against JSON Schemas.
  - Supports `implementation.kind == "python_function"` (local Python) and `"node_red"` (HTTP to Node-RED flows).
  - Integrates email service + Kaggle flows + payments ledger.
- `validate_capabilities.py` – helper to validate all registered capabilities.

Example: run a smoke test for the `send-invoice-email-python` capability:

```bash
.venv/bin/python executor.py
```

### 3.2 FastAPI Service – Company Brain API

`service_api.py` exposes a single process that wraps planning, execution, evaluation, metrics, and agents.

Endpoints (non-exhaustive):

- `GET /health` – basic healthcheck.
- `POST /execute-capability` – run a capability by `capability_id` with validated input.
- `GET /plan-for-offer` – score capabilities for the sample offer at `business/offer_send_invoice_saas.json`.
- `POST /evaluate-offer` – end-to-end evaluation (execution + business score).
- `GET /improvement-suggestions` – history-based capability improvement suggestions.
- `GET /revenue-metrics` – aggregate metrics over the local payment ledger.
- `POST /agents/{persona_id}/message` – run one **spectate → mutate → dictate** tick for an agent persona.

Run the API locally:

```bash
. .venv/bin/activate
uvicorn service_api:app --host 0.0.0.0 --port 8000
```

Smoke tests for the API and agents:

```bash
.venv/bin/python service_api_smoke.py
```

### 3.3 Agent Personas and Knowledge Stack

Key pieces:

- `agent_persona.py` – base `AgentPersona` abstraction and concrete personas:
  - `CapabilityRDPersona` and `OverseerPersona` for R&D sessions.
  - `WebSearchPersona`, `WebResearchPersona`, `BrowserPersona`, `ArxivBrowserPersona`.
  - `WikidataSparqlPersona` for SPARQL over a local Wikidata endpoint.
  - `MemoryDemoPersona` for per-agent vector memory.
  - `FormalReasoningPersona` backed by a formal OWL KB.
  - `AiderCodegenPersona` and `MacgtTeamPersona` for MACGT-style codegen experiments.
- `agent_knowledge/bright_data/*.md` – locally mirrored docs for Bright Data tools.
- `vector_store.py`, `vector_memory.py` – lightweight vector memory with per-agent stores.
- `formal_reasoner.py` + `docs/formal-kb-setup.md` – OWL-based formal reasoning layer (OpenCyc / KBpedia), configured via `config/kb.yaml`.
- `knowledge_graph.py` + `knowledge_graph_demo.py` – Memgraph-based knowledge graph integration.

Mission / loops:

- `company_planner.py`, `company_brain.py` – goal → capability planning and dry-run loops.
- `evaluation.py`, `revenue_metrics.py`, `logging_utils.py` – evaluation, metrics, logging.
- `deal_flow.py`, `offer_enrichment.py`, `offer_proposals.py`, `outbound_outreach.py` – email-based deal flow and outreach (with guardian classifier).
- `improvement_loop.py`, `history_analysis.py`, `tool_discovery.py`, `rnd_capability_bridge.py` – automated capability improvement pipeline.
- `mission_controller.py`, `policy_guardrails.py` – mission orchestration + safety guardrails.

Demo entrypoints live under `demos/` (e.g. market insight team, formal KB demos, vector memory demos, Wikidata team demo).

---

## 4. Repository Layout (High Level)

```text
automator/                # Schema-driven workflow engine and CLI
schemas/                  # Capability, IO, effects, and higher-level JSON Schemas
config/                   # Knowledge stack configuration (formal KB, vector store, etc.)
business/                 # Example offers / business specs
agent_persona.py          # Agent abstractions + concrete personas
service_api.py            # FastAPI service exposing company brain + agents
executor.py               # Capability execution engine (Python + Node-RED)
company_brain.py          # High-level planner + dry-run loop
company_planner.py        # Offer → capability scoring and planning
deal_flow.py              # Email-based deal ingestion with guardian classifier
mission_controller.py     # Mission orchestration loop
biomimicry/               # Biomimicry & schemaon experiments
docs/                     # Design docs (multi-agent KB, neuro-symbolic, roadmap, etc.)
demos/                    # Small runnable demos for KB, formal reasoning, market insight, etc.
mcp_host/, mcp_tools*.py  # MCP host and tools for external MCP servers
scripts/                  # One-off ingestion / experiment scripts (Wikidata, Bright Data, MACGT, etc.)
```

For more context on long-term direction, see:

- `AUTONOMOUS_COMPANY_ROADMAP.md`
- `AUTONOMOUS_COMPANY_BEST_PRACTICES.md`
- `docs/multi-agent-kb-roadmap.md`

---

## 5. Getting Started Recipes

Some quick end-to-end flows you can try after setup:

1. **Run automator arXiv example**
   ```bash
   .venv/bin/python automator/automator run automator/examples/arxiv-search.yaml
   ```
2. **Start the company brain API and call a persona**
   ```bash
   uvicorn service_api:app --host 0.0.0.0 --port 8000
   # In another shell:
   curl -X POST http://localhost:8000/agents/echo/message \
     -H 'Content-Type: application/json' \
     -d '{"kind": "ping", "payload": {"msg": "hello"}}'
   ```
3. **Evaluate the invoice offer & see revenue metrics**
   ```bash
   curl http://localhost:8000/plan-for-offer
   curl -X POST http://localhost:8000/evaluate-offer
   curl http://localhost:8000/revenue-metrics
   ```

This README is intentionally high-level; individual modules and docs in this repo go much deeper on each subsystem as you explore.

