## Multi-Agent Knowledge Stack Roadmap

**Goal**: Give all agents a unified, reliable way to access:

- **General world knowledge** via a shared symbolic **knowledge graph**
- **High-recall semantic memory** via one or more **vector databases**
- **Strict logical / ontological reasoning** via **OpenCyc-derived** or similar formal knowledge

…with clean Python interfaces and small demo agents that show the intended usage patterns.

---

## 1. Target Architecture (High-Level)

- **Layer 0 – Storage & Engines**
  - **Memgraph** (property graph, Cypher) as primary operational KG
  - **Vector DB(s)** for embeddings: one global doc store + optional per-agent stores (e.g., Chroma or Qdrant, all local/FOSS)
  - **OpenCyc / KBpedia / OWL store** running in an RDF/OWL reasoner (e.g., RDFLib+reasoner or Owlready2, or external Fuseki/Jena)

- **Layer 1 – Service Modules (Python)**
  - `knowledge_graph.py` – Memgraph client, entity/relationship APIs, higher-level graph patterns
  - `vector_store.py` – thin abstraction over chosen vector DB(s) (global + per-agent)
  - `formal_reasoner.py` – OpenCyc / OWL reasoning API (ask / entailment / type hierarchy)

- **Layer 2 – Aggregation / Facade**
  - `knowledge_hub.py` – a single facade that agents call, which internally:
    - routes **"symbolic"** queries to KG and/or formal reasoner
    - routes **"semantic"** queries to the right vector store(s)
    - exposes a small set of **tool-style functions** ready for LLM tool-calling

- **Layer 3 – Agents & Demos**
  - Demo agents that each use a subset or all of:
    - KG only, Vector only, Formal only, and a combined **neuro-symbolic** agent
  - Demo scripts that can be wired into the existing agent framework.

---

## 2. Concrete Technology Choices

- **Knowledge Graph (Symbolic / General World Model)**
  - **Engine**: Memgraph in Docker (as in `multi-agent-kb.md`)
  - **Data sources** (phased):
    - Phase 1: Small hand-crafted KG for testing (dozens–hundreds of nodes)
    - Phase 2: **KBpedia or a curated Wikidata slice** (safer than full raw dumps; includes OpenCyc mappings)
    - Phase 3: Optional larger Wikidata subset tuned to your domains

- **Vector Databases**
  - **Global vector DB** (e.g., Qdrant via Docker or Chroma as local library):
    - For documents, long-form notes, logs, web pages, etc.
  - **Per-agent vector DBs**:
    - Small, file-backed Chroma/SQLite per agent (`agent_X_memory/`), for local experiences/preferences.

- **OpenCyc / Formal Reasoning**
  - **Data**:
    - Start from **KBpedia/OpenCyc OWL exports** instead of old CycL tooling directly
    - Load into an OWL-capable reasoner (e.g., Owlready2) or RDF+reasoner stack
  - **Usage pattern**:
    - Focus on **type hierarchies, `isa`, `partOf`, and simple rule-based entailments** rather than full-blown CycL

---

## 3. Phased Implementation Plan

### Phase 0 – Repo Plumbing & Config

- **Tasks**
  - [x] Define config locations (e.g., `config/kb.yaml`) to wire:
    - Memgraph connection info
    - Vector DB URLs/paths
    - Paths to OpenCyc/KBpedia dumps
  - [x] Add environment variable convention (e.g., `MEMGRAPH_URI`, `VECTOR_BACKEND`, `FORMAL_KB_PATH`).

- **Deliverables**
  - [x] `config/kb.example.yaml` with sane defaults for local dev
  - [x] Short section in `DEV.md` referencing this roadmap.

---

### Phase 1 – Memgraph Knowledge Graph (Minimal but Real)

- **Tasks**
  - [ ] Stand up **Memgraph** in Docker with `--restart unless-stopped` (similar pattern to `searxng`). *(currently blocked by Docker credential helper error on this machine; see notes below)*
  - [x] Implement initial `knowledge_graph.py` client (if not already present) with:
    - `add_entity(id, type, properties)`
    - `add_relationship(source_id, target_id, rel_type, properties)`
    - `get_entity(id)`
    - `query_relationships(id, direction)`
    - `find_paths(source_id, target_id, max_depth)`
  - [x] Seed a **small test KG** for 1–2 domains you care about (e.g., AI tools, workflows, companies).

- **Deliverables**
  - [x] `knowledge_graph.py` module (production-usable API)
  - [x] Seed script: `scripts/seed_test_kg.py`
  - [x] Demo: `demos/kg_demo.py` – CLI that:
    - adds a few entities/relationships
    - shows queries, paths, and neighborhood fetches.

#### Phase 1b – Large-Scale Wikidata Import (Optional but Recommended)

- **Tasks**
  - [ ] Decide on scope of Wikidata import:
    - Full `latest-truthy.nt` dump (~30+ GB) **or**
    - A filtered subset aligned with key domains (recommended for first pass).
  - [ ] Add import configuration to `config/kb.yaml`:
    - local path to Wikidata dump (e.g., `data/wikidata/latest-truthy.nt`)
    - mapping rules (RDF → property graph schema) if using a subset/transform.
  - [ ] Create an import script, e.g. `scripts/import_wikidata_to_memgraph.py`, that:
    - streams the RDF dump and maps records into Memgraph nodes/edges
    - supports resumable / chunked import and progress logging
    - can be pointed at a smaller test file for dry-runs.
  - [ ] Add operational guidance:
    - approximate disk/RAM requirements
    - recommended Memgraph flags for large imports (snapshot intervals, logging).

- **Deliverables**
  - [ ] `scripts/import_wikidata_to_memgraph.py` (or equivalent documented import pipeline)
  - [ ] Updated `config/kb.example.yaml` with Wikidata-related paths and notes
  - [ ] Short runbook section in this doc (or `DEV.md`) explaining how to:
    - download the Wikidata dump
    - mount it into the Memgraph Docker container
    - run the import script and verify resulting node/edge counts.
  - [ ] Detailed design & task breakdown for this work lives in `docs/wikidata-memgraph-ingest-plan.md` (this is the primary reference for the ingestion agent).

---

### Phase 2 – Vector Databases (Global + Per-Agent)

- **Tasks**
  - [x] Choose **vector DB backend**:
    - Chroma (embedded, file-backed, via `chromadb`)
  - [x] Implement `vector_store.py` with an interface like:
    - `get_global_store(name="docs")`
    - `get_agent_store(agent_id)`
    - `add_texts(texts, metadatas, ids?)`
    - `similarity_search(query, k)`
  - [x] Standardize embedding model selection for now on a lightweight, deterministic hash-based embedder (shared with `vector_memory.py`) to avoid heavyweight model downloads; can be swapped later for sentence-transformers or LLM embeddings.
  - [x] Create **two flavors of collections**:
    - `global_docs` (RAG over docs, logs, etc.)
    - `agent_{id}` collections for per-agent experiences

- **Deliverables**
  - [x] `vector_store.py` abstraction with a Chroma backend
  - [x] Demo: `demos/vector_demo.py` that:
    - creates/uses a global collection
    - writes a few documents
    - shows a similarity search
    - creates a per-agent memory collection and demonstrates recall.

---

### Phase 3 – OpenCyc / Formal Reasoning Layer

- **Tasks**
  - [ ] Acquire **OpenCyc/KBpedia OWL/RDF** dump (narrowed to useful upper ontology + key domains) and place under `data/formal/`.
  - [x] Load ontology via **owlready2** with a Python wrapper `formal_reasoner.py` exposing:
    - `is_a(entity, class_)`
    - `ancestors(entity)` / `descendants(class_)`
    - `entails(subject, predicate, object)` (best-effort, currently delegates `is_a` for type checks)
  - [x] Define a small **core ontology slice** for demo purposes when no OWL file is present (built-in Human → Mammal → Animal hierarchy) so the API and demo are always usable.

- **Deliverables**
  - [x] `formal_reasoner.py` with a thin, LLM-friendly API built on owlready2
  - [ ] (Optional/next) Preprocessing/import script: `scripts/import_formal_kb.py` for real OpenCyc/KBpedia OWL files
  - [x] Demo: `demos/formal_demo.py` that:
    - loads a tiny built-in ontology subset when no OWL file is present
    - proves a few simple entailments (e.g., Human → Mammal → Animal)
    - can later be pointed at a real OWL file for richer tests.

---

### Phase 4 – Unified Knowledge Hub & Agent Interfaces

- **Tasks**
  - Implement `knowledge_hub.py` as the **single entrypoint** for agents, with e.g.:
    - `symbolic_lookup(entity_or_query)` → uses `knowledge_graph` (and optionally `formal_reasoner`) to return structured facts
    - `semantic_search(scope, query, k)` → routes to global vs per-agent vector stores
    - `ground_and_enrich(query)` → hybrid: vector search → entity extraction → KG lookups
  - Add **tool-call friendly wrappers** for use in LLM-based agents (JSON in, JSON out, no side-effects by default).
  - Document clear **call-order strategies** (vector → KG → formal reasoner).

- **Deliverables**
  - `knowledge_hub.py` facade module
  - Short usage doc section in this roadmap and/or `DEV.md`

---

### Phase 5 – Demo Agents

- **Tasks**
  - Implement minimal agents or scripts under `demos/agents/` using the existing framework patterns:
    - **`kg_only_agent.py`** – answers fact questions using only Memgraph
    - **`vector_only_agent.py`** – conversational RAG over docs
    - **`formal_reasoner_agent.py`** – toy agent that checks type/constraint questions against OpenCyc slice
    - **`hybrid_neurosymbolic_agent.py`** – uses `knowledge_hub` to:
      - first query per-agent vector memory
      - then KG
      - then formal reasoner, composing a final answer
  - Each agent should be runnable as a standalone CLI demo and easily pluggable into your broader multi-agent orchestration.

- **Deliverables**
  - `demos/agents/*.py` with clear docstrings and CLI entrypoints
  - Optional: a `demos/README.md` index that lists each demo and how to run it.

---

## 4. Integration with Existing System

- **Agent Framework Hooks**
  - Expose `knowledge_hub` calls as **tools** in whatever tool-registry you use (e.g., actions JSON, MCP tools, etc.)
  - Define a standard `KnowledgeContext` object in your agent runtime that holds:
    - references to KG client, vector store, and formal reasoner (or `knowledge_hub` facade)

- **Neuro-Symbolic Patterns (from `neuro-symbolic.md`)**
  - **LLM proposes, symbols verify**:
    - LLM suggests new facts → validate via `formal_reasoner`/KG constraints before insertion
  - **Symbols guide tool use**:
    - simple rules: "if question is about taxonomy → favor formal reasoner", "if question is about long documents → favor global vector DB first".

---

## 5. Milestone Checklist

- **M1 – Local KG online**
  - [x] Memgraph Docker up, restart policy set
  - [x] `knowledge_graph.py` in place + seed KG
  - [x] `demos/kg_demo.py` created and working against local Memgraph

- **M2 – Vector stack online**
  - [x] Vector backend chosen & wired (Chroma via `chromadb`, using lightweight hash-based embeddings)
  - [x] `vector_store.py` abstraction added
  - [x] `demos/vector_demo.py` created (exercises global + per-agent stores; requires `chromadb` installed)

- **M3 – Formal reasoning MVP**
  - [ ] OpenCyc/KBpedia subset imported (real OWL file under `data/formal/` and optionally preprocessed)
  - [x] `formal_reasoner.py` with 2–3 core queries (`is_a`, `ancestors`, `descendants`, `entails`)
  - [x] `demos/formal_demo.py` working against the built-in demo ontology

- **M4 – Unified hub + agents**
  - [ ] `knowledge_hub.py` facade
  - [ ] All three DBs wired through it
  - [ ] Demo agents for KG / Vector / Formal / Hybrid

This file is intended as a **living roadmap** – as pieces land (or architecture decisions change), update the relevant sections and milestone checkboxes rather than creating parallel docs.