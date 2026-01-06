## Wikidata → Memgraph Ingestion Plan

**Goal**: Enable a separate coding agent to build a robust, resumable pipeline that ingests a large Wikidata dump (30+ GB truthy RDF) into the Memgraph knowledge graph used by our agents.

This document focuses on:

- Selecting and preparing Wikidata dumps
- Designing a property-graph schema for Memgraph
- Implementing a scalable ETL/import pipeline
- Operational concerns (disk/memory, monitoring, resumability)
- Concrete tasks and file locations for implementation

This work corresponds to **Phase 1b – Large-Scale Wikidata Import** in `multi-agent-kb-roadmap.md`.

---

## 1. Environment & Constraints

- **Host**: WSL2 on Alienware, 32 GB RAM, 1 TB disk
- **KG engine**: Memgraph running via Docker container named `memgraph`:
  - Bolt: `bolt://localhost:7687`
  - Data volume: `mg_data` mounted at `/var/lib/memgraph`
- **Repo layout assumptions**:
  - Dumps and staging live under `data/` at repo root:
    - `data/wikidata/raw/` – downloaded dumps
    - `data/wikidata/processed/` – filtered/derived files
  - Memgraph ingest tooling lives under `scripts/`.
  - Config is in `config/kb.yaml` (copy of `config/kb.example.yaml`).

**Design goals**:

- Ingestion should be **resumable** (no need to restart from scratch after interruption).
- We should be able to ingest **small test subsets** before full 30+ GB import.
- Resulting graph should support **fact lookup** and simple reasoning, not every esoteric Wikidata feature.

---

## 2. Data Selection Strategy

### 2.1. Primary source

Use the **truthy RDF dump** from Wikidata (latest):

- Example URL (subject to change):
  - `https://dumps.wikimedia.org/wikidatawiki/entities/latest-truthy.nt.gz`
- After download and decompression:
  - `data/wikidata/raw/latest-truthy.nt`

### 2.2. Full vs subset

Given size and complexity, plan for **two tiers**:

- **Tier A – Subset for development** (recommended first):
  - Filter the full dump down to a smaller `.nt` file (e.g., a few million triples) focused on:
    - Entities with `instance of (P31)` = human, organization, software, place, scientific article, etc.
    - Properties we care about (e.g., `P31` instance-of, `P279` subclass-of, `P17` country, `P361` part-of, `P27` citizenship, etc.).
  - This can be done via external tools or a custom filter script (`scripts/filter_wikidata_subset.py`).

- **Tier B – Larger/full import**:
  - Once Tier A works and proves schema and performance, extend the pipeline to handle the full `latest-truthy.nt` file.

### 2.3. Config entries

Extend `config/kb.yaml` with something like:

```yaml
wikidata:
  raw_path: "./data/wikidata/raw/latest-truthy.nt"
  subset_path: "./data/wikidata/processed/dev-subset.nt"  # optional, for Tier A
  mode: "subset"  # or "full"
  batch_size: 1000  # triples per transaction
  resume_state_path: "./data/wikidata/processed/import_state.json"
```

---

## 3. Property Graph Schema Design

We need a **Memgraph-friendly property graph** derived from Wikidata’s RDF.

### 3.1. Node model

- **Node identity**:
  - Each Wikidata item becomes a node keyed by its Q-ID:
    - Example: `Q42` → node with `id: "Q42"` and label `Item` (plus more specific labels).

- **Labels**:
  - Always assign `:Item`.
  - Optionally derive more specific labels based on `instance of (P31)` and/or `subclass of (P279)` hierarchies, e.g.:
    - `:Human`, `:Organization`, `:Software`, etc.
  - This can be a later enhancement; initial version can stick with `:Item` only.

- **Key properties** (non-exhaustive):
  - `id`: string, e.g. `"Q42"` (unique ID)
  - `label_en`: human-readable label (if available)
  - `description_en`: short description
  - `aliases_en`: list of aliases

Where to get these: either from the RDF dump (language-tagged literals) or from JSON dumps if you add that later; initial version may prioritize RDF-only and skip labels/aliases, or handle only `@en`-tagged literals.

### 3.2. Edge model

- Treat **object properties** (triples where object is another entity) as relationships:

  - Triple: `<subject> <predicate> <object>` → relationship if:
    - `subject` and `object` are both Q-IDs (items), and
    - `predicate` is one of a whitelisted set we care about.

- Relationship pattern:

  - Node: `(a:Item {id: "Q42"})`
  - Node: `(b:Item {id: "Q1"})`
  - Triple `Q42 P31 Q1` → `(a)-[:P31]->(b)`

- For readability, we can optionally map selected predicates to nicer relationship types in Memgraph:

  - `P31` → `:INSTANCE_OF`
  - `P279` → `:SUBCLASS_OF`
  - `P361` → `:PART_OF`
  - etc.

For a first pass, an agent can keep raw property IDs as rel types (`:P31`, `:P279`), and a later pass can add alias relationships or views.

### 3.3. Data model simplifications (Phase 1b)

- Ignore **literal-valued triples** initially (dates, numbers, etc.), or:
  - Only keep a minimal set (e.g., birth date, population) as node properties.
- Ignore **qualifiers/references** in this first phase.
- Focus on building a **clean graph of entities + key relationships** that is useful for traversals and simple fact lookup.

These simplifications keep the ETL tractable for a first implementation.

---

## 4. Import Pipeline Design

We will build a Python-based importer that **streams the `.nt` file** and writes to Memgraph via `neo4j`/Bolt, in **batches**, with a simple resume mechanism.

### 4.1. Command-line entrypoint

Create `scripts/import_wikidata_to_memgraph.py` with a CLI like:

```bash
python scripts/import_wikidata_to_memgraph.py \
  --config config/kb.yaml \
  --mode subset        # or full
```

Key options:

- `--input` (override path from config)
- `--batch-size` (override batch)
- `--resume` / `--no-resume`

### 4.2. Parsing RDF N-Triples

- The input format (truthy `.nt`) uses N-Triples.
- Options:
  - Use a lightweight streaming parser (e.g., `rdflib` in streaming mode) **or**
  - Hand-parse N-Triples with regex/splitting (carefully) to avoid heavy deps.

For a separate agent, a safe recommendation is:

- Use `rdflib` if allowed to add it as a dependency, but configure it for **streaming/iterative parsing**, not full in-memory load.
- For each triple:
  - Extract `subject`, `predicate`, `object`.
  - Normalize `subject` and `object` URIs to Q-IDs when applicable.

### 4.3. Filtering strategy

Implement a **filter function** that decides if a triple should be kept and how:

- Only consider triples where `subject` is a Wikidata item (Q-ID).
- If `object` is an item (Q-ID) and `predicate` is in our **relationship whitelist** → treat as edge.
- If `object` is a literal and `predicate` is in a **property whitelist** → store as node property.

Keep the whitelists in config or at top of the script, e.g.:

```python
RELATION_PREDICATES = {
    "P31": "INSTANCE_OF",
    "P279": "SUBCLASS_OF",
    "P361": "PART_OF",
    # ...
}

LITERAL_PROPERTIES = {
    "P569": "birth_date",
    "P571": "inception",
    # ...
}
```

### 4.4. Batch writing to Memgraph

- Use `KnowledgeGraphClient` or direct `neo4j` driver with custom Cypher.
- Accumulate **batches** of nodes and edges in memory, then send as transactions.

Example Cypher pattern for a batch (pseudo-code the agent can refine):

```cypher
// For nodes
UNWIND $nodes AS row
MERGE (n:Item {id: row.id})
SET n += row.props

// For edges
UNWIND $rels AS row
MATCH (a:Item {id: row.source_id})
MATCH (b:Item {id: row.target_id})
MERGE (a)-[r:`P31`]->(b)    // or row.rel_type
```

Implementation notes:

- Avoid creating duplicate nodes repeatedly by using `MERGE` on `id`.
- Consider separating node and rel batches to simplify error handling.
- Tune `batch_size` (e.g., 500–5,000 triples) based on performance and memory.

### 4.5. Resumability

Maintain a simple **state file** (JSON) to track how far the importer has progressed:

- Fields:

```json
{
  "input_path": "./data/wikidata/raw/latest-truthy.nt",
  "bytes_processed": 123456789,
  "triples_processed": 987654,
  "last_commit_at": "2025-12-15T03:21:00Z"
}
```

- On startup with `--resume`:
  - Seek to `bytes_processed` in the file and continue parsing from there.
  - If `input_path` in state does not match current input, ignore or warn.

This doesn’t need to be perfect checkpointing, just good enough to avoid starting from zero after an interruption.

### 4.6. Verification queries

After (subset) import, run simple sanity checks via `mgconsole` or `KnowledgeGraphClient`:

- Node/edge counts:

```cypher
MATCH (n) RETURN count(n) as nodes;
MATCH ()-[r]->() RETURN count(r) as rels;
```

- Basic patterns:

```cypher
// Random instance-of edges
MATCH (a:Item)-[:P31]->(b:Item) RETURN a.id, b.id LIMIT 10;

// Class hierarchy
MATCH (a:Item)-[:P279]->(b:Item) RETURN a.id, b.id LIMIT 10;
```

Add these to the script as optional `--verify` steps or to documentation in `DEV.md`.

---

## 5. Operational Considerations

### 5.1. Disk and memory

- Ensure there is enough free disk under `data/wikidata/` for:
  - Compressed + decompressed dumps.
  - Any subsets/processed files.
- Monitor Memgraph’s `mg_data` volume growth.

### 5.2. Memgraph configuration

For large imports, consider exposing some Memgraph flags via Docker environment (can be added later):

- Snapshot interval (`--storage-snapshot-interval-sec`)
- Logging level
- Transaction limits

These can be configured via `docker run` `-e MEMGRAPH="..."` or equivalent.

### 5.3. Import runtime

- Full import of 30+ GB may take **hours**.
- Build and test the pipeline on the **subset** first to avoid wasting time.

---

## 6. Concrete Implementation Tasks for the Ingestion Agent

The following checklist is meant for a separate coding agent to execute.

### 6.1. Config & directories

- [ ] Ensure the following directories exist (and create them if not):
  - `data/wikidata/raw/`
  - `data/wikidata/processed/`
- [ ] Extend `config/kb.example.yaml` (and `config/kb.yaml` locally) with a `wikidata` section as described above.

### 6.2. Download & subset tooling

- [ ] Add a helper script `scripts/download_wikidata.sh` (optional but helpful) that:
  - Downloads `latest-truthy.nt.gz` into `data/wikidata/raw/`.
  - Decompresses it to `latest-truthy.nt`.
- [ ] (Optional but recommended) Implement `scripts/filter_wikidata_subset.py` that:
  - Reads `latest-truthy.nt` line-by-line.
  - Produces a much smaller `dev-subset.nt` based on a simple heuristic (e.g., only certain predicates and/or only subjects with `Q` IDs in a small range) for quick testing.

### 6.3. Import script

- [ ] Create `scripts/import_wikidata_to_memgraph.py` with:
  - CLI using `argparse`:
    - `--config`, `--input`, `--mode`, `--batch-size`, `--resume`.
  - Safe main entrypoint `if __name__ == "__main__": ...`.
  - Integration with `KnowledgeGraphClient` or direct `neo4j` driver.
  - Streaming N-Triples parser.
  - Filtering and mapping to node/edge batches.
  - Periodic state-file updates for resumability.

### 6.4. Schema mapping logic

- [ ] Implement a mapping layer inside the import script that:
  - Extracts Q-IDs from URIs.
  - Distinguishes item→item triples (edges) vs. item→literal triples (node props).
  - Uses a configurable whitelist of predicates for edges and literal properties.
  - Uses `MERGE` Cypher patterns for nodes and edges in batches.

### 6.5. Testing & validation

- [ ] Test the importer against `dev-subset.nt`:
  - Ensure no crashes, batches commit successfully.
  - Run the verification Cypher queries to confirm nodes/edges exist.
- [ ] Measure approximate throughput and memory usage.
- [ ] Add basic logging: counts of triples read, nodes/edges created, time per batch.

### 6.6. Documentation updates

- [ ] Update `docs/multi-agent-kb-roadmap.md` Phase 1b progress checkboxes as pieces land.
- [ ] Optionally add a short section in `DEV.md` under **Knowledge stack configuration**:
  - How to run the Wikidata download script.
  - How to run the import script (subset vs full).
  - How to confirm the graph is populated.

---

## 7. Handoff Notes for the Coding Agent

- You **do not** need to fully optimize for production-scale performance on the first pass.
  - Prioritize **correctness, resumability, and clear logging**.
- Start with the **subset** flow end-to-end:
  - Once `dev-subset.nt` can be ingested cleanly and queried, generalizing to the full dump is mostly a matter of scale tuning.
- Keep the pipeline **modular**:
  - Parsing, filtering, mapping, and writing to Memgraph should be separable so later agents (or humans) can tweak each step independently.
- As you work, keep `docs/wikidata-memgraph-ingest-plan.md` and `docs/multi-agent-kb-roadmap.md` updated with:
  - Any deviations from this plan
  - Known limitations
  - TODOs for later enhancement (e.g., qualifiers, references, labels, language-specific properties).
