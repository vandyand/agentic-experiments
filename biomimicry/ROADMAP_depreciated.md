## Biomimetic Brain Roadmap

This is a **living roadmap** for the biomimetic “synthetic brain” system, grounded in:

- **Cortical columns / Thousand Brains Theory** (Reason Units / `CorticalColumn`)
- **Global Workspace / Thalamus** (Global Workspace Theory)
- **Hippocampus / Episodic Memory** (vector + symbolic memory)
- **Active Inference & Self-rewarding LMs** (LLM-as-judge, self-play, evolution)

It is organized as **phased TODOs**. Each checkbox is meant to be realistically completable in a single focused coding session.

---

## Phase 0 — Scaffolding & Conventions

- [x] **Create package structure**
  - [x] Add `biomimicry/__init__.py` (even if empty for now).
  - [x] Add `biomimicry/cortical_column.py` (empty class stub + docstring).
  - [x] Add `biomimicry/global_workspace.py` (empty class stub + docstring).
  - [x] Add `biomimicry/hippocampus.py` (empty class stub + docstring).
  - [x] Add `biomimicry/evolution.py` (for tournament + prompt mutation).
  - [x] Add `biomimicry/demos/` package (for runnable examples).

- [x] **Model + IO conventions**
  - [x] Standardize **default LLM backend**:
    - [x] Use `nvidia/nemotron-3-nano-30b-a3b:free` via OpenRouter for:
      - [x] Column inference (`CorticalColumn.step`).
      - [x] LLM-as-judge rubrics.
      - [ ] (Optional later) embeddings, or define a dedicated embedding model.
  - [x] Define a small helper module, e.g. `biomimicry/llm_backend.py`, that:
    - [x] Wraps OpenRouter calls with:
      - [x] Model selection (Nemotron by default).
      - [x] Strict JSON-schema hydration (using existing x40-style tooling patterns).
      - [x] Timeouts, retries, and logging.

- [x] **Schemas & logging**
  - [x] Create `schemas/biomimicry/` (under repo `schemas/` root) for:
    - [x] `cortical_column_input.schema.json`
    - [x] `cortical_column_output.schema.json`
    - [x] `llm_judge_rubric.schema.json`
    - [x] `brain_tick_trace.schema.json` (later).
  - [ ] Generate each schema via `openai_gen_vetted_schema.sh` using clear NL specs.
  - [x] Decide on log file locations:
    - [x] Column-level ticks → `runs/biomimicry/columns.jsonl`.
    - [x] Workspace ticks → `runs/biomimicry/workspace.jsonl`.
    - [x] Evolution events → `runs/biomimicry/evolution.jsonl`.

---

## Phase 1 — Single Cortical Column + Nemotron Judge

**Goal:** One robust `CorticalColumn` implementation and one Nemotron-based LLM-as-judge rubric, exercised on simple tasks.

### 1.1 CorticalColumn contract & implementation

- [x] **Specify JSON contract**
  - [x] Design `CorticalColumnInput` schema fields:
    - [x] `unit_id: string`
    - [x] `sensory_input: object | string` (task-specific payload).
    - [x] `global_broadcast: object | null` (last workspace broadcast).
    - [x] `meta: {tick: int, task_type: string, ...}`.
  - [x] Design `CorticalColumnOutput` schema fields:
    - [x] `prediction: string` (column’s internal “explanation” / expectation).
    - [x] `prediction_error: number` (0.0–1.0).
    - [x] `action_vote: object`:
      - [x] `kind: string` (e.g. `"tool_call" | "no_op" | "plan"`).
      - [x] `tool_name?: string`.
      - [x] `arguments?: object`.
    - [x] `confidence: number` (0.0–1.0).
    - [x] `aux?: object` (optional diagnostics for debugging).

- [x] **Implement `CorticalColumn`**
  - [x] Class signature in `cortical_column.py`:
    - [x] `__init__(self, column_id: str, system_prompt: str, model: str = DEFAULT_MODEL, …)`.
    - [x] `step(self, input_state: dict, global_broadcast: dict | None) -> dict`.
  - [x] Within `step`:
    - [x] Construct a prompt using:
      - [x] Column’s `system_prompt`.
      - [x] Structured `sensory_input`.
      - [x] Optional `global_broadcast` and minimal “past context”.
    - [x] Call Nemotron via `llm_backend` with `cortical_column_output` JSON Schema.
    - [x] Validate outputs against schema (relying on strict mode + local AJV if needed).
    - [x] Log a single JSONL record with:
      - [x] Tick info, input, output, model metadata, timing.

### 1.2 LLM-as-Judge rubric helper

- [x] **Schema & rubric**
  - [x] Define `llm_judge_rubric.schema.json` with fields:
    - [x] `correctness: number (0–10)`.
    - [x] `efficiency: number (0–10)`.
    - [x] `clarity: number (0–10)`.
    - [x] `overall_score: number (0–1)`.
    - [x] `reasoning: string`.
  - [x] Write a generic prompt template for Nemotron:
    - [x] Takes `task_description`, `column_output`, `ground_truth?`, and rubric explanation.
    - [x] Asks for strict JSON matching the schema.

- [x] **Helper implementation**
  - [x] Add `score_output(task: dict, column_output: dict) -> dict` in a new module, e.g. `biomimicry/judge.py`:
    - [x] Build the Nemotron judge prompt.
    - [x] Call `llm_backend` with `llm_judge_rubric` schema.
    - [x] Return parsed rubric object + `overall_score`.
    - [x] Log evaluations to `runs/biomimicry/judgments.jsonl`.

### 1.3 Toy demos

- [x] **Numeric prediction demo**
  - [x] Script `biomimicry/demos/number_sequence_demo.py`:
  - [x] Generate sequences like `[1,2,3] -> 4`, `[2,4,6] -> 8`.
  - [x] Feed as `sensory_input` to a single column across small episodes.
  - [x] Use a simple rule-based “ground truth” and the judge rubric to:
  - [ ] Measure `prediction_error` trends over ticks.
  - [ ] Confirm the column can achieve non-trivial accuracy.

- [ ] **Simple code-generation demo (optional in Phase 1)**
  - [ ] Script `biomimicry/demos/code_fix_demo.py`:
    - [ ] Provide a tiny buggy Python snippet and expected behavior.
    - [ ] Let the column propose a fix (`action_vote` → suggested patch text).
    - [ ] Use tests + judge rubric to score the attempt.

---

## Phase 2 — Small Cortical Field + Global Workspace

**Goal:** 5–10 columns, basic gating, and a Thalamus-like `GlobalWorkspace` that selects a winner per tick.

### 2.1 Multi-column setup

- [x] **Column pool initialization**
  - [x] In `global_workspace.py`, create `BiomimicBrainConfig`:
    - [x] `num_columns: int`.
    - [x] `column_prompts: list[str]` (can be random initial seeds).
    - [x] `task_types: list[str]` (e.g. `"math"`, `"code"`, `"planning"`).
  - [x] Initialize `CorticalColumn` instances with diverse prompts (e.g. “analytical”, “skeptical”, “creative”, etc.).

- [x] **Gating function (which columns run)**
  - [x] Implement an initial heuristic `gate(task_type) -> list[column_ids]`:
    - [x] For now, simple mapping (Phase 2 uses all columns for all tasks).
    - [ ] Later replace with embedding-based or stats-based gating.

### 2.2 GlobalWorkspace tick loop

- [x] **Workspace API**
  - [x] Implement class `GlobalWorkspace`:
    - [x] `tick(sensory_input: dict, task_type: str) -> dict`:
      - [x] Query hippocampus (stub in Phase 2) for past episodes (or just return empty).
      - [x] Compute `global_broadcast` from retrieved context (or empty).
      - [x] Select active columns via `gate`.
      - [x] Call `column.step` for each active column.
      - [x] Score each column output via `judge.score_output`.
      - [x] Select winner index.
      - [x] Return:
        - [x] `winner_action`, `winner_reasoning`, `scores`, `global_broadcast`, and a per-tick trace.

- [x] **Logging**
  - [x] Append each tick as a row in `runs/biomimicry/workspace.jsonl` containing:
    - [x] Task, active column IDs, per-column scores, winner, and optional outcome.

### 2.3 Workspace demos

- [x] **Multi-column numeric demo**
  - [x] Add `biomimicry/demos/workspace_number_sequence_demo.py` to:
    - [x] Use `GlobalWorkspace.tick` instead of single column.
    - [ ] Compare performance of:
      - [ ] Best single column.
      - [ ] Workspace-selected winner.

- [ ] **Mixed-task demo**
  - [ ] Script `biomimicry/demos/mixed_tasks_demo.py`:
    - [ ] Interleave small math tasks and small code tasks.
    - [ ] Track which columns are selected per task type and whether the workspace tends to pick sensible “specialists”.

---

## Phase 3 — Hippocampus / Episodic Memory

**Goal:** Integrate vector-based episodic memory so the brain can recall similar past states and outcomes.

### 3.1 Memory backend

- [x] **Backend choice**
  - [x] Reuse existing `vector_memory.py` abstraction.
  - [x] Decide on embedding model:
    - [x] Use the existing hash-based `embed_text` for demo-scale memory.

- [x] **Hippocampus class**
  - [x] Implement `Hippocampus` in `hippocampus.py`:
    - [x] `store(episode: dict) -> None`:
      - [x] Compute embedding from a text summary of the episode.
      - [x] Persist to vector store with metadata (`task_type`, winner column_id, scores, etc.).
    - [x] `recall(query: dict, task_type: str, k: int) -> list[dict]`:
      - [x] Compute query embedding from new task + (optional) current broadcast.
      - [x] Return top-k most similar episodes.

### 3.2 Integrating with GlobalWorkspace

- [x] Modify `GlobalWorkspace.tick` to:
  - [x] On each tick, call `hippocampus.recall(...)` before running columns.
  - [x] Summarize retrieved episodes into a short `memory_context` object.
  - [x] Inject `memory_context` into `global_broadcast`.

- [x] After executing the winner’s `action` (in demos / workspace):
  - [x] Build an `episode_record` with:
    - [x] Sensory input, global broadcast, winner output, judge scores, winner column ID.
  - [x] Call `hippocampus.store(episode_record)`.

### 3.3 Memory-aware demos

- [x] **Repeated-task demo**
  - [x] Add a memory-aware numeric demo:
    - [x] Present the same tasks multiple times (`memory_number_sequence_demo.py`).
    - [x] Show that:
      - [x] Hippocampus retrieves similar episodes (non-empty `memory_context` on repeats).
      - [x] Column decisions and judge scores improve or avoid repeating failures (basic analysis / visualization via `memory_number_sequence_analysis.py`).

---

## Phase 4 — Tournament Evolution of Column Prompts

**Goal:** Evolve column “specialties” via tournaments and prompt mutation, rather than hard-coding roles.

### 4.1 Performance tracking

- [x] Add light-weight **per-column stats**:
  - [x] Maintain rolling history (in-memory + per-tick flush to `runs/biomimicry/evolution.jsonl`) of:
    - [x] Tasks attempted per column.
    - [x] Judge scores per column per task_type.
    - [x] Win/loss counts when columns compete on the same task.

### 4.2 Tournament runner

- [x] Implement `run_tournament(tasks: list[dict])` in `evolution.py`:
  - [x] For each sampled task (Phase 4.2: uses existing evolution logs rather than re-running tasks):
    - [x] Aggregate per-column judge scores from `evolution.jsonl`.
    - [x] Update/interpret per-column stats as fitness estimates.
  - [x] After all tasks:
    - [x] Compute fitness per column (e.g. average overall_score, weighted by task counts).

### 4.3 Selection + mutation

- [x] **Selection**
  - [x] Rank columns by fitness.
  - [x] Keep top X% (e.g. 20%) as survivors.
  - [x] Identify bottom Y% (e.g. 40%) as replacement candidates.

- [x] **Prompt mutation & crossover**
  - [x] Implement `mutate_prompt(prompt: str) -> str`:
    - [x] Use gpt-5-mini + vetted `prompt_evolution.schema.json` to generate mutated prompts, with deterministic local fallback (add/remove instructions, adjust tone, inject explicit heuristics discovered from logs). Prompts are encouraged, but not strictly required, to stay reasonably short.
  - [x] Implement `crossover_prompts(p1: str, p2: str) -> str`:
    - [x] Use gpt-5-mini + vetted `prompt_evolution.schema.json` to synthesize child prompts that merge behaviors from both parents, with deterministic sentence-level crossover fallback.
  - [ ] Generate new prompts from survivors and assign them to replacement columns.
  - [ ] Log old/new prompts and fitness deltas to `evolution.jsonl`.

### 4.4 Scheduling evolution

- [ ] In `GlobalWorkspace` or a separate orchestrator:
  - [ ] Maintain a tick or task counter.
  - [ ] Every `tournament_interval` tasks:
    - [ ] Call `run_tournament` on a sampled task set.
    - [ ] Apply selection + mutation.

---

## Phase 5 — Scaling, Gating, and Integration

**Goal:** Scale to O(100) virtual columns, add better gating, and start integrating with the broader repo (agents, missions, evaluation harnesses).

### 5.1 Sparse activation & gating

- [ ] Replace heuristic `gate()` with embedding/statistics-based gating:
  - [ ] Maintain per-column “expertise embeddings” (e.g. average embedding of tasks where it scored highly).
  - [ ] For a new task, pick top-k columns by similarity in embedding space.

- [ ] Optionally train a **lightweight classifier**:
  - [ ] Inputs: simple features about the task (length, domain hints, etc.).
  - [ ] Output: probability distribution over columns or column “families”.

### 5.2 Agent & API exposure

- [ ] Expose the brain as an `AgentPersona`:
  - [ ] Add `BiomimicryBrainPersona` to `agent_persona.py`:
    - [ ] `kind="brain_tick"` messages with payload:
      - [ ] `task_type`, `task_description`, and optional environment state.
    - [ ] On `dictate`, emit:
      - [ ] `brain_decision` with action + reasoning + confidence + episode summary.

- [ ] Add **FastAPI wrapper** (optional, similar to `service_api.py`):
  - [ ] `/biomimicry/brain/tick` endpoint that runs one `GlobalWorkspace.tick`.
  - [ ] `/biomimicry/brain/tournament` endpoint for offline evaluation / evolution.

### 5.3 Evaluation integration

- [ ] Integrate with x40/x41 evaluation harnesses:
  - [ ] Define a `brain_episode` schema and traces compatible with `agent_trace` style.
  - [ ] Add a small scorer that treats the brain as a “meta-agent” and logs `AgentEvaluationResult`-like objects.
  - [ ] Compare performance of:
    - [ ] Single LLM baseline.
    - [ ] Biomimetic brain (multi-column + workspace + hippocampus + evolution).

---

## Phase 6 — Hardening, Observability, and Future Directions

**Goal:** Make this system robust, observable, and ready to drive real capabilities.

- [ ] **Observability**
  - [ ] Build simple analysis notebooks / scripts:
    - [ ] Column fitness over time.
    - [ ] Evolution lineage for prompts.
    - [ ] Task-type vs column specialization heatmaps.
  - [ ] Add summary printers (CLI tools) over JSONL logs.

- [ ] **Safety & guardrails**
  - [ ] Add policy filters before executing real-world `action_vote`s (reuse `policy_guardrails.py` patterns).
  - [ ] Add budget & rate limiting per episode/mission.

- [ ] **Future extensions (placeholders)**
  - [ ] More faithful Active Inference implementations (explicit generative models, free energy approximations).
  - [ ] Richer symbolic memory (tie into `knowledge_graph.py` / `formal_reasoner.py`).
  - [ ] Multi-brain experiments (multiple biomimetic brains collaborating or competing).

---

This roadmap should be updated **as we land concrete implementations**: mark checkboxes, add sub-items, and adjust phases as reality teaches us more about what works best.

