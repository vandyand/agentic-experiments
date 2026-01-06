## Schemaon Roadmap – Mycelium-Style Schema Networks

This is a **living roadmap** for the Schemaon pivot: an atomic, schema-first intelligence primitive that grows like mycelium via replication, mutation, and POET-style co-evolution of **Schemaons and tasks**.

Foundational references (when in doubt, re-read these):

- `biomimicry/docs/schemaon-info.md` – distilled definition of `Schemaon`, `SchemaonNetwork`, `MyceliumEvolution`, and `SchemaonEcosystem`.
- `biomimicry/docs/schemaons-pivot.md` – full narrative and research grounding (including POET-style dynamics).

Key principles:

- **Schemaon = atomic reasoning unit**:
  - Strict `input_schema` and `output_schema` (JSON Schema).
  - Deterministic process: gpt-5-nano in strict JSON mode (via `OpenAIJSONClient`, defaulting to `gpt-5-nano` unless `BIOMIMICRY_LLM_MODEL` is overridden).
  - Hard validation + logging under `runs/schemaons/{id}.jsonl`.
- **Networks = mycelium**:
  - Schemaons connect only where output/input schemas are compatible.
  - Networks grow by spawning schema/prompt variants that prove higher fitness.
- **Tasks are Schemaons (or close variants)**:
  - A task is just another schema-bound transformation (e.g. “generate a test case,” “evaluate an answer”).
  - This avoids a separate “task generator” primitive; tasks and Schemaons co-evolve.
- **Ecosystem = POET-style loop**:
  - Populations of Schemaons and task-Schemaons co-evolve using intrinsic motivations (surprise, empowerment, skill progress).
  - No fixed benchmark task set; the curriculum emerges.

Each checkbox below should be realistically completable in a focused coding session.

---

## Phase 0 – Foundations & Reuse

**Goal:** Reuse existing biomimicry scaffolding and LLM tooling as the substrate for Schemaons.

- [x] **LLM backend**
  - [x] Use `OpenAIJSONClient` (`biomimicry/llm_backend.py`) for strict JSON hydration.
  - [x] Keep `BIOMIMICRY_LLM_MODEL` environment override (default `gpt-5-nano` for all Schemaon and brain JSON-mode calls).
  - [ ] Ensure **all biomimicry OpenAI calls** (Schemaons, judges, legacy brain components) flow through this client or an equivalent configuration, so that changing the default model is centralized.

- [ ] **Schema-generation tooling alignment**
  - [ ] Continue to use `openai_json_schemas/openai_gen_vetted_schema.sh` (with its own robust model defaults, e.g. gpt-5-mini/5.1) for generating and vetting schemas.
  - [ ] Add a small helper or doc snippet showing how to:
    - [ ] Regenerate a Schemaon input/output schema from natural-language spec.
    - [ ] Validate new schemas against `openai_json_of_schema.sh` before wiring them into Schemaons.

- [x] **Schema tooling**
  - [x] Use `openai_json_schemas/openai_gen_vetted_schema.sh` to generate OpenAI-compatible JSON Schemas.
  - [x] Maintain `schemas/biomimicry/` as the canonical home for Schemaon-related schemas.

- [x] **Logging conventions**
  - [x] Keep `runs/biomimicry/` for brain-era logs (columns, workspace, evolution).
  - [ ] Establish `runs/schemaons/` for Schemaon + Ecosystem logs:
    - [ ] Per-Schemaon logs: `runs/schemaons/{schemaon_id}.jsonl`.
    - [ ] Ecosystem generations: `runs/schemaons/ecosystem.jsonl`.

---

## Phase 1 – Single Schemaon Primitive

**Goal:** Implement and exercise the `Schemaon` class as the atomic, schema-bound reasoning unit.

- [ ] **Schemaon contract**
  - [ ] Add `biomimicry/schemaon.py` with:
    - [ ] `@dataclass class Schemaon` mirroring the doc in `schemaon-info.md`:
      - [ ] `id: str`
      - [ ] `input_schema: Dict[str, Any]`
      - [ ] `system_prompt: str`
      - [ ] `output_schema: Dict[str, Any]`
    - [ ] `process(self, input_data: Dict[str, Any]) -> Dict[str, Any]` that:
      - [ ] Validates `input_data` against `input_schema` (hard error on failure).
      - [ ] Calls `OpenAIJSONClient.complete_json` with `output_schema` in strict mode.
      - [ ] Parses and validates the JSON output against `output_schema` (hard error).
      - [ ] Appends `{input, output, timestamp}` to `runs/schemaons/{self.id}.jsonl`.

- [ ] **Example schemas (vetted)**
  - [ ] Use `openai_gen_vetted_schema.sh` to create:
    - [ ] `schemas/biomimicry/schemaon_number_input.schema.json` (e.g., numeric sequence input).
    - [ ] `schemas/biomimicry/schemaon_number_output.schema.json` (prediction + explanation).

- [ ] **Toy demo: number prediction Schemaon**
  - [ ] Add `biomimicry/demos/schemaon_number_demo.py` that:
    - [ ] Instantiates a single Schemaon using the number input/output schemas.
    - [ ] Runs it on a small set of sequences `[1,2,3]→4`, `[2,4,6]→8`, etc.
    - [ ] Prints predictions and validates that logs are written under `runs/schemaons/`.

---

## Phase 2 – SchemaonNetwork (Mycelium Graph)

**Goal:** Compose Schemaons into a small, schema-checked directed network and run data through it.

- [x] **Network core**
  - [x] Add `SchemaonNetwork` (see `schemaon-info.md` for reference structure):
    - [x] `schemaons: Dict[str, Schemaon]`.
    - [x] `edges: List[Tuple[str, str]]` (directed edges `from_id -> to_id`).
    - [x] `add_schemaon(schemaon: Schemaon)` to register nodes.
    - [x] `connect(from_id: str, to_id: str)` that:
      - [x] Loads `from_schema = schemaons[from_id].output_schema`.
      - [x] Loads `to_schema = schemaons[to_id].input_schema`.
      - [x] Enforces `_schema_compatible(from_schema, to_schema)` (structural subtyping helper).
      - [x] Raises `IncompatibleSchemaError` on mismatch.

- [x] **Network execution**
  - [x] Implement `run_tick(input_data: Dict, source_id: str) -> List[Dict]`:
    - [x] BFS/queue traversal starting at `source_id`.
    - [x] At each node:
      - [x] Call `schemaon.process(current)` and append `{"node": id, "result": result}` to the trace.
      - [x] Enqueue children where `from == node_id` in `edges`.
      - [x] Update `current = result` when propagating along a single linear chain.
      - [x] On errors (validation / LLM), append `{"node": id, "error": ...}` and stop.

- [x] **Linear network demo (code pipeline)**
  - [x] Build example network from `schemaon-info.md`:
    - [x] `parse_code` → `assess_complexity` → `propose_refactor`.
    - [x] Store the respective input/output schemas under `schemas/biomimicry/`.
  - [x] Add `biomimicry/demos/schemaon_code_pipeline_demo.py` that:
    - [x] Constructs this 3-node network.
    - [x] Runs a simple Python function snippet through it.
    - [x] Prints the trace and confirms strict validation at each hop.

---

## Phase 3 – MyceliumEvolution (Schemaon-Level Evolution)

**Goal:** Implement tournament-style evolution over a SchemaonNetwork, before introducing task co-evolution.

- [x] **Fitness evaluation**
  - [x] Add `MyceliumEvolution` helper (see `schemaon-info.md` for reference):
    - [x] `tournament(network: SchemaonNetwork, test_cases: List[Dict], generations: int)`.
    - [x] For each generation:
      - [x] For each Schemaon, run `.process` on all `test_cases`.
      - [x] Score success heuristically for now (1.0 on success, 0.0 on error) and compute average fitness per Schemaon.

- [x] **Variant spawning**
  - [x] Implement `SchemaonNetwork.spawn_variant(parent_id: str, mutation: Dict) -> Schemaon` as in the docs:
    - [x] Mutate:
      - [x] `system_prompt` (e.g., add deterministic guidance via `_tweak_prompt`).
      - [ ] `input_schema` (relax/tighten constraints).
      - [ ] `output_schema` (add new fields).
  - [x] In the tournament:
    - [x] Select top 50% of Schemaons by fitness.
    - [x] For each survivor, spawn at least one prompt-mutated variant.
    - [ ] Extend to schema-mutated variants and integrate replacements when beneficial.

- [x] **Logging**
  - [x] Log each generation’s summary under `runs/schemaons/mycelium_evolution.jsonl`:
    - [x] Per-Schemaon fitness.
    - [x] Survivors.
    - [x] Variants added per generation.

---

## Phase 4 – SchemaonEcosystem (Co-evolving Schemaons & Tasks)

**Goal:** Implement the `SchemaonEcosystem` loop where Schemaons and tasks co-evolve via intrinsic motivation, inspired by POET-style dynamics.

### 4.1 Ecosystem structure & single tick

- [x] **Core data model**
  - [x] Add `SchemaonEcosystem` (see `schemaons-pivot.md` / `schemaon-info.md`):
    - [x] `schemaons: Dict[str, Schemaon]`.
    - [x] `tasks: Dict[str, Task]`, where `Task` is currently a `@dataclass` with `input_template`, `expected_schema`, and `description`, explicitly noting it is intended to be Schemaon-like (task-as-Schemaon can be introduced later).
    - [x] `history: List[Dict]` for per-generation stats.
  - [x] Seed the ecosystem:
    - [x] Reuse existing Schemaons from the code-pipeline network as the initial population.
    - [x] Define a small set of hand-crafted tasks (easy vs. harder code functions) as initial Tasks.

- [x] **Single-tick fitness matrix**
  - [x] Implement `SchemaonEcosystem.tick()` that:
    - [x] Runs all Schemaons on all tasks’ `input_template`.
    - [x] Scores each (Schemaon, Task) pair via a simple success/failure heuristic (1.0 if `process` succeeds, 0.0 on exception), to be upgraded to `_llm_as_judge(task, output)` in later phases.
    - [x] Produces a `fitness_matrix: Dict[schemaon_id, Dict[task_id, score]]` and `avg_fitness` per Schemaon.
    - [x] Logs the matrix and basic stats (avg fitness, counts, generation index) to `runs/schemaons/ecosystem.jsonl`.

### 4.2 Intrinsic motivations

- [x] **Implement intrinsic metrics** per Schemaon (see pivot doc):
  - [x] Surprise: variance in fitness across tasks, normalized by mean (when multiple tasks exist).
  - [x] Skill progress: difference between current and previous average fitness (using `history[-1]["avg_fitness"]`).
  - [x] Empowerment: proxy via output diversity across tasks (unique successful outputs / successful attempts).
  - [x] Composite intrinsic score as a weighted sum of these components.

- [x] **Log intrinsic scores**
  - [x] Extend ecosystem history entries with:
    - [x] Per-Schemaon intrinsic metrics under `intrinsic_scores`.
    - [ ] (Optional later) Global aggregates (average surprise, progress, empowerment).

### 4.3 Co-evolution: spawning & culling

- [x] **Spawn Schemaon variants**
  - [x] From the top X% by intrinsic score:
    - [x] Spawn **LLM-mutated** Schemaons using `mutate_prompt` (gpt-5-nano + `prompt_evolution.schema.json`, with deterministic fallback) and add them to the ecosystem.
    - [x] Spawn **LLM-crossover** Schemaons using `crossover_prompts` over top Schemaon prompts.
    - [ ] Later: spawn schema-mutated Schemaons (e.g., adding reasoning fields to output schema) via dedicated schema-evolution flows.

- [x] **Spawn task variants**
  - [x] Measure task “quality” from the fitness matrix (preference for tasks with non-trivial average fitness near 0.5).
  - [x] For high-quality tasks:
    - [x] Use **LLM-based mutation** via `task_evolution.schema.json` + `OpenAIJSONClient` to propose new `input_template` + `description`, with deterministic fallback (e.g., tweak code snippet/comment).

- [x] **Cull low-fitness individuals**
  - [x] Remove a fraction (e.g., worst ~30%) of Schemaons by average fitness.
  - [x] Remove a fraction of tasks with lowest average fitness across Schemaons (trivial or unhelpful tasks).

---

## Phase 5 – POET-Style Open-Ended Dynamics

**Goal:** Move from a simple co-evolution loop to a more fully POET-style system where Schemaons and tasks form an autocurriculum.

- [x] **Environment/Task pairing & transfer**
  - [x] Maintain explicit pairings between Schemaons and tasks:
    - [x] `SchemaonEcosystem.pairings: Dict[task_id, schemaon_id]` updated via `update_pairings()` using the latest fitness + intrinsic scores.
  - [x] Periodically (as part of `evolve_once`):
    - [x] Mutate tasks to generate harder or more diverse variants (LLM-based via `task_evolution.schema.json`).
    - [x] Allow strong Schemaons (top intrinsic scorers) to be considered for all tasks; `update_pairings()` will reassign tasks to better-performing Schemaons, implementing a basic form of agent transfer.
    - [ ] Later: refine transfer criteria to focus explicitly on learning potential (e.g., tasks where fitness is improving but not yet saturated).

- [x] **Learning-progress-based fitness**
  - [x] Shift Schemaon culling to emphasize **learning progress** in addition to static fitness by using a combined score `(avg_fitness + progress)` when selecting weakest Schemaons to remove.
  - [x] Track and log per-task average fitness and progress (`task_avg_fitness`, `task_progress`) in the ecosystem history.
  - [x] Use task progress in task culling so that chronically stagnant or unhelpful tasks are more likely to be removed than those still driving learning.

- [x] **Advanced logging & analysis**
  - [x] Add analysis scripts that:
    - [x] Summarize number of Schemaons/tasks and mean fitness over generations (`schemaon_ecosystem_analysis.py`).
    - [x] Show per-task fitness/progress traces and flag potential “stepping-stone” tasks based on non-trivial progress.

---

## Phase 6 – Integration & Applications

**Goal:** Connect Schemaon ecosystems back to the broader repo and real-world capabilities.

- [ ] **Exposing Schemaons as capabilities**
  - [ ] Wrap stable Schemaon pipelines as capabilities in the main capability registry (e.g., code refactorers, analyzers).

- [ ] **Agent & API exposure**
  - [ ] Add an `AgentPersona` that delegates to a SchemaonNetwork or SchemaonEcosystem tick.
  - [ ] Optionally add FastAPI endpoints for:
    - [ ] Running a Schemaon pipeline.
    - [ ] Inspecting SchemaonEcosystem state and history.

- [ ] **Evaluation integration**
  - [ ] Design evaluation tasks for Schemaon pipelines (e.g., code assessment, data transformations).
  - [ ] Compare:
    - [ ] Single-LLM baselines.
    - [ ] Hand-designed pipelines.
    - [ ] Evolved Schemaon networks.

---

As we implement each phase, we should:

- Keep the **docs as the source of truth** (especially `schemaon-info.md` and `schemaons-pivot.md`).
- Favor **schema-first designs**: update schemas and code together.
- Maintain rich **JSONL logs** for all Schemaon and Ecosystem activity to enable post-hoc analysis and visualization.

