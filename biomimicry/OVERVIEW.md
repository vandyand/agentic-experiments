## Biomimetic Brain – Project Overview

This document orients new contributors to the **biomimicry brain** project: goals, design principles, architecture, and how it fits into the wider repo.

For detailed implementation tasks, see `biomimicry/ROADMAP.md`.

---

## 1. Goal and High-Level Idea

We are building a **synthetic brain** inspired by:

- **Cortical columns / Thousand Brains Theory** – many small, similar “Reason Units” (`CorticalColumn`s) that each make local predictions and action proposals.
- **Global Workspace Theory (GWT)** – a central **Global Workspace / Thalamus** that selects a “winner” among columns each tick and broadcasts that result as the current “conscious” state.
- **Hippocampal episodic memory** – a fast, associative **Hippocampus** layer that recalls similar past situations from vector memory and injects them into the current context.
- **Active Inference & Self-rewarding LMs** – columns and evolution are driven by **LLM-as-judge** scoring, not hand-coded reward functions.

The system is meant to:

- Make decisions by competition and voting, not by a fixed manager tree.
- Learn specializations over time (different columns become good at different task types) via **tournaments + evolution of prompts**.
- Be **schema-first, tick-based, and log-heavy**, consistent with the rest of this repo.

---

## 2. Key Design Principles

- **Tick-based, not daemons**: Everything runs in discrete ticks (one “brain step” at a time). No hidden infinite loops; long-running behavior comes from repeatedly calling tick functions in orchestrators.
- **Schema-first I/O**: All column and judge I/O goes through strict **JSON Schemas** (see `schemas/biomimicry/`). We use the existing x40-style `json_schema` + strict output patterns.
- **Nemotron as default model**: By default, all biomimicry components use:
  - `nvidia/nemotron-3-nano-30b-a3b:free` (via OpenRouter) for:
    - Column inference (`CorticalColumn.step`).
    - LLM-as-judge scoring.
  - This choice is based on internal benchmarking documented in `openrouter_json_healing.md` (high JSON reliability under strict schema mode).
- **LLM-as-judge for “meaning”**:
  - We do not hard-code success metrics wherever possible.
  - Instead, we ask an LLM judge:
    - “Given this task, action, and outcome, how good was this? What’s the score and why?”
  - This **LLM evaluation layer** becomes the “meaning space” that columns and the evolution loop optimize against.
- **Emergent specialization**:
  - Columns are initialized with diverse prompts (e.g., “analytical”, “skeptical”, “creative”) rather than fixed roles.
  - Periodic tournaments plus selection/mutation of prompts produce emergent specialists (math solvers, code fixers, planners, skeptics, etc.).

---

## 3. Core Components

At a high level, the biomimicry system is made of four main pieces:

### 3.1 CorticalColumn (Reason Unit)

- **File**: `biomimicry/cortical_column.py`
- **Contract**: `step(input_state, global_broadcast) -> output` where:
  - Input is a structured JSON object (`CorticalColumnInput` schema) containing:
    - `sensory_input` (task-specific data),
    - `global_broadcast` (last workspace “conscious thought”),
    - simple metadata (tick, task_type, etc.).
  - Output (`CorticalColumnOutput` schema) contains:
    - `prediction` (its explanation / expectation),
    - `prediction_error` (0–1),
    - `action_vote` (proposed action or tool call),
    - `confidence` (0–1).
- **Implementation**:
  - Internally, each column calls Nemotron via a strict JSON schema, conditioned on its **system prompt** (“personality”) and the structured input.
  - Each column keeps lightweight internal context (e.g., prompt, IDs, possibly local memory keys), but no opaque, hidden global state.

### 3.2 GlobalWorkspace (Thalamus / GWT)

- **File**: `biomimicry/global_workspace.py`
- **Role**:
  - Holds a **pool of columns** and a gating policy that decides which subset to run for a given task.
  - On each tick:
    1. Queries the hippocampus for relevant episodes (or does nothing in early phases).
    2. Constructs a `global_broadcast` context.
    3. Selects active columns and calls `CorticalColumn.step` for each.
    4. Scores each column’s output via **LLM-as-judge** (Nemotron).
    5. Picks a **winner** according to those scores.
    6. Returns the winner’s action + reasoning + scores and logs a per-tick trace.

### 3.3 Hippocampus (Episodic Memory)

- **File**: `biomimicry/hippocampus.py`
- **Role**:
  - Wraps existing **vector memory** abstractions (`vector_memory.py` / `vector_store.py`) to:
    - Store episodes: `(task, broadcast, action, outcome, judge scores, column_id)` with embeddings.
    - Recall similar past episodes given a new task + context.
  - The GlobalWorkspace uses these recalls to inject short summaries like:
    - “Previously, doing X led to Y,” which are passed down to columns as part of `global_broadcast`.

### 3.4 Evolution (Self-Play Tournaments)

- **File**: `biomimicry/evolution.py`
- **Role**:
  - Periodically:
    - Runs **tournaments** where many columns attempt the same tasks.
    - Scores each attempt with the LLM-as-judge rubric.
    - Tracks per-column fitness over tasks.
  - Implements **selection + mutation + crossover** over column prompts:
    - Keeps top-performing prompts.
    - Mutates/crosses them to create new columns, replacing poor performers.
  - Over time, this pushes the system toward **specialization** and better task performance without manually assigning roles.

---

## 4. Relationship to the Rest of the Repo

- **Service & personas**:
  - The brain can be surfaced as a new `AgentPersona` (e.g. `BiomimicryBrainPersona`) and/or FastAPI endpoint, so other systems can call it for **one brain tick at a time**.
  - This follows the existing `spectate → mutate → dictate` pattern rather than inventing new agent machinery.
- **Evaluation harnesses**:
  - The project piggybacks on the x40/x41 **JSON-schema + LLM-as-judge** tools to:
    - Define schemas for brain ticks and episodes.
    - Score the brain as a meta-agent, comparing it to baselines (single LLM, standard planner, etc.).
- **Vector/knowledge layers**:
  - Hippocampus leverages the repo’s **vector memory** tooling.
  - Future phases may hook into `knowledge_graph.py` and `formal_reasoner.py` for richer symbolic memory.

---

## 5. Roadmap and How to Contribute

The implementation plan lives in **`biomimicry/ROADMAP.md`**, organized into phases:

- **Phase 0** – Scaffolding, schemas, Nemotron backend helper.
- **Phase 1** – Single `CorticalColumn` + Nemotron LLM-as-judge + toy demos.
- **Phase 2** – Multi-column `GlobalWorkspace` with basic gating.
- **Phase 3** – Hippocampus integration (vector memory + recall).
- **Phase 4** – Tournament evolution of column prompts.
- **Phase 5+** – Scaling, gating improvements, integration with personas / APIs / evals, observability, and more faithful Active Inference.

When you pick up work on this project:

- Start by reading:
  - `biomimicry/docs/top-level.md` – high-level biomimetic architecture.
  - `biomimicry/docs/refinement.md` – advisory commentary on reward, evolution, self-play.
  - `biomimicry/ROADMAP.md` – concrete TODOs.
- Choose one or two unchecked items in the relevant phase.
- Keep changes:
  - **Schema-aligned** (update schemas + code together).
  - **Tick-based** (no hidden background loops).
  - **Well-logged** (JSONL under `runs/biomimicry/`).

This project is explicitly experimental, but it is grounded in published work (Thousand Brains, GWT, hippocampal memory, self-rewarding LMs, NEAT-style evolution) and in the repo’s existing architecture. Treat the roadmap and this overview as starting points, not rigid constraints—update them as experiments teach us what works best.

