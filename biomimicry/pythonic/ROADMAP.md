## Pythonic Layer Roadmap – Constraint‑Verified Code Solvers

This roadmap tracks work for the **`biomimicry/pythonic`** layer: a pragmatic, evolution‑friendly substrate for **Python code generation, sandboxed execution, and property‑based verification**, aligned with the Schemaon ecosystem and the “structured openness” design in `setup.info` and `docs/other-stuff.info`.

Each phase should be completable in focused coding sessions. Treat this file as **living**: update checkboxes, adjust scope, and add notes as we learn.

---

## Phase 0 – Layout & Core Types

**Goal:** Establish a clean package structure and core data models that encode “structured openness” for tasks and verification oracles.

- [x] **Package skeleton**
  - [x] Add `pythonic/__init__.py` with a brief module docstring and version/metadata.
  - [x] Add `pythonic/tasks.py` for task specifications and oracles.
  - [x] Add `pythonic/sandbox.py` for restricted execution utilities.
  - [x] Add `pythonic/solvers.py` for solver generation and validation helpers.
  - [ ] (Optional) Add `pythonic/grammar.py` for CFG/EBNF and guidance helpers if needed.

- [x] **Task spec & oracle models**
  - [x] Define a `TaskSpec` dataclass (or pydantic model) with fields roughly:
    - [x] `task_id: str`
    - [x] `description: str` (free‑form, open‑ended)
    - [x] `input_shape: Dict[str, Any]` (minimal type + size)
    - [x] `output_shape: Dict[str, Any]`
    - [x] `verification_oracle: VerificationOracle`
    - [x] `examples: List[Dict[str, Any]]` (optional)
  - [x] Define a `VerificationOracle` model with:
    - [x] `type: Literal["python_lambda", "executable_spec", "equivalence_class", "statistical_test"]`
    - [x] Optional fields for each oracle subtype, starting with `python_lambda: str`.
  - [x] Add JSON Schema(s) for `TaskSpec` / `VerificationOracle` under `schemas/biomimicry/` (or a `schemas/biomimicry/pythonic/` subdir) using the existing schema tooling.

- [ ] **Doc alignment**
  - [ ] Ensure `TaskSpec` and `VerificationOracle` match the intent of `pythonic/docs/setup.info` and `biomimicry/docs/other-stuff.info` (structured openness, oracle‑centric verification).

---

## Phase 1 – Python Sandbox & Restricted Execution

**Goal:** Implement a safe, fast sandbox for running candidate Python solutions with timeouts and import restrictions.

- [x] **AST‑based import filter**
  - [x] Implement `scan_imports(code: str) -> None` in `sandbox.py` that:
    - [x] Parses the code with `ast.parse`.
    - [x] Rejects any `import` / `from ... import ...` whose module is not in an `ALLOWED_MODULES` whitelist (e.g., `math`, `collections`, `itertools`, `functools`, `bisect`, `heapq`).
    - [x] Raises a clear error (custom `SandboxError`) on violation.

- [x] **Restricted builtins environment**
  - [x] Define `ALLOWED_BUILTINS` (no `open`, `exec`, `eval`, `__import__`, filesystem, or OS primitives).
  - [x] Construct a `restricted_globals` dict with:
    - [x] `__builtins__` limited to safe functions (`abs`, `len`, `range`, `min`, `max`, `sum`, etc.).
    - [x] Pre‑imported safe stdlib modules keyed by name.

- [x] **Execution with timeouts**
  - [x] Implement `run_solver_with_timeout(code: str, input_data: Any, timeout_ms: int = 1000) -> Any`:
    - [x] Calls `scan_imports` first.
    - [x] Uses `exec` with `restricted_globals` to define a `solve` function.
    - [x] Executes `solve(input_data)` under a timeout (`signal.alarm` or a cross‑platform helper already used in the repo, if available).
    - [x] Returns the result or raises/returns a well‑typed timeout error.
  - [ ] Add unit tests for:
    - [ ] Simple pure‑Python functions.
    - [ ] Disallowed imports.
    - [ ] Infinite loops / long‑running code (timeout behavior).

---

## Phase 2 – Task Generation & Property‑Based Tests

**Goal:** Turn Task Schemaons into generators of `TaskSpec` instances with `python_lambda` oracles and build a test harness that uses those specs.

- [x] **TaskSpec JSON integration**
  - [x] Add helper(s) to serialize/deserialize `TaskSpec` to/from JSON for LLM I/O.
  - [x] Provide a canonical `TASK_SPEC_SCHEMA` (OpenAI‑compatible JSON Schema) for strict output.

- [x] **Task Schemaon contract**
  - [x] Add a `TaskSchemaon` configuration and/or convenience factory that:
    - [x] Wraps a `Schemaon` instance whose input is a high‑level natural‑language instruction (e.g., “generate a challenging but solvable computational problem”).
    - [x] Outputs a `TaskSpec` JSON object validated against `TASK_SPEC_SCHEMA`.

- [x] **Test generation from TaskSpec**
  - [x] Implement `generate_tests_from_task(task: TaskSpec, num_tests: int = 50) -> List[TestCase]` that:
    - [x] Samples random inputs consistent with `task.input_shape`.
    - [x] Packs the `verification_oracle` (initially `python_lambda`) into each test case.
  - [x] Define a small `TestCase` model: `{ "input": Any, "oracle": VerificationOracle }`.

- [x] **Property‑based execution harness**
  - [x] Implement `check_solution(candidate_code: str, test: TestCase, timeout_ms: int) -> bool` that:
    - [x] Uses `run_solver_with_timeout` to execute `solve(input)` from `candidate_code`.
    - [x] Evaluates the oracle (currently via `eval` of the `python_lambda` string in a restricted locals/globals environment).
    - [x] Returns a boolean success indicator (and optionally an error structure).
  - [x] Add a demo script (e.g., `demos/pythonic_task_demo.py`) that:
    - [x] Instantiates a hand‑written `TaskSpec` (e.g., sorting or palindrome).
    - [x] Runs a simple candidate solver across generated tests.
    - [x] Prints a summary of passes/failures.

---

## Phase 3 – Solver Generation & Syntax Validation

**Goal:** Use structured LLM outputs to synthesize candidate Python solutions and verify them before sandboxed execution.

- [x] **Solver output schema**
  - [x] Define `SOLVER_OUTPUT_SCHEMA` (JSON Schema) with at least:
    - [x] `function_name: str` (valid Python identifier).
    - [x] `function_code: str` (full function definition).
    - [x] `explanation: str`.
    - [x] `complexity_estimate: Enum[...]` (e.g., `"O(1)"`, `"O(n)"`, `"O(n log n)"`, ...).

- [x] **Syntax and safety checks**
  - [x] Implement `validate_python_syntax(code: str) -> tuple[bool, str]` via `ast.parse`.
  - [x] Optionally reuse/import the sandbox’s `scan_imports` to pre‑screen generated code before executing.

- [x] **Solver generation helper**
  - [x] Implement `generate_solver_code(task: TaskSpec, solver_prompt: str) -> Dict[str, Any]` in `solvers.py` that:
    - [x] Calls `OpenAIJSONClient.complete_json` with `SOLVER_OUTPUT_SCHEMA` in strict mode.
    - [x] Validates syntax and annotates the result with `valid: bool` and `syntax_error: Optional[str]`.
    - [x] Optionally runs a small sanity test (`run_solver_with_timeout` on a few sampled inputs) before returning.

- [x] **End‑to‑end demo**
  - [x] Add a demo (e.g., `demos/pythonic_solver_demo.py`) that:
    - [x] Uses a simple `TaskSpec` (e.g., sort, palindrome).
    - [x] Calls `generate_solver_code` to get a `solve` function.
    - [x] Runs property‑based tests from Phase 2 and prints a score.

---

## Phase 4 – Integration with Schemaon Ecosystem

**Goal:** Bridge the pythonic layer into the existing `Schemaon`, `SchemaonNetwork`, and `SchemaonEcosystem` abstractions.

- [x] **TaskSpec ↔ Schemaon Task alignment**
  - [x] Add helpers to convert between pythonic `TaskSpec` and the `Task` dataclass in `schemaon_ecosystem.py` (or extend `Task` to carry a `TaskSpec` payload).
  - [x] Ensure fitness and intrinsic metrics can leverage pythonic verification outcomes (e.g., success rate across tests).

- [x] **Pythonic Schemaons**
  - [x] Add a “PythonicTaskSchemaon” preset that:
    - [x] Uses the `TaskSpec` schema for outputs.
    - [x] Is seeded with prompts encouraging rich, open‑ended computational tasks and robust `python_lambda` oracles.
  - [x] Add a “PythonicSolverSchemaon” preset that:
    - [x] Takes a `TaskSpec` (plus examples) as input.
    - [x] Emits candidate solver code conforming to `SOLVER_OUTPUT_SCHEMA`.

- [x] **Ecosystem loop**
  - [x] Build a small SchemaonEcosystem configuration that:
    - [x] Treats Pythonic Task Schemaons as task generators. *(initial demo uses a fixed TaskSpec; TaskSchemaon can be plugged in next)*
    - [x] Treats Solver Schemaons as agents attempting tasks.
    - [x] Uses property‑based verification to compute fitness.
    - [x] Logs evolution under `runs/schemaons/` consistent with existing conventions.

---

## Phase 5 – Tester–Planter Engine & Planted Certifier Tasks

**Goal:** Redesign task generation into a **tester–planter** engine that, starting from planted graph problems, produces constraint‑only certifier (and, later, loss‑based) tasks with guaranteed solutions, tunable difficulty, and evolving rules.

- [x] **Problem class formalization**
  - [x] Define an internal `PlantedTaskSpec` (or equivalent) that separates:
    - [x] `public_task: TaskSpec` (what solvers see: description, input/certificate spec, oracle).
    - [x] `planting_meta` (hidden: domain, family, size/difficulty parameters, planting strategy).
  - [x] Choose initial task families in the “NP‑like certifier” sweet spot:
    - [x] Subset‑selection / subset‑sum on integer lists. *(legacy; future work focuses on graphs)*
    - [x] Additional families: planted graph clique and simple grid row-sum CSPs. *(graphs are the primary target going forward)*

- [x] **LLM‑facing planter schema (Lite tranche)**
  - [x] Add a strict `PlantedCertifierSpecLite` JSON Schema under `schemas/biomimicry/` with:
    - [x] Explicit fields for `domain`, `family`, difficulty knobs, input/certificate structures, and oracle metadata.
    - [x] Flat, hydrator‑friendly shape with `additionalProperties: false` and fully‑specified `required` list.
  - [x] Implement a corresponding Lite dataclass and converter (in `planted_tasks_lite.py`) that maps Lite specs into `PlantedTaskSpec` + `TaskSpec`.

- [ ] **Graph‑focused CFG problem generator** *(legacy / partially superseded by Pythonic genomes)*
  - [x] Define a **single, graph‑only context‑free grammar** (CFG) that describes planted graph problem specifications, following the advisory “Graph CFG” skeleton:
    - [x] Core logic layer (AND/OR/NOT, combinations of predicates).
    - [x] Graph domain predicates (e.g., `connected`, `has_cycle`, `max_degree < k`, `clique_size >= k`, etc.).
  - [x] Integrate this grammar into a dedicated OpenAI tool (Lark‑based CFG) so GPT‑5‑nano can only emit syntactically valid graph predicate specs.
    - [x] Add `build_graph_constraint_tool(...)` helper in `pythonic/graph_cfg_tool.py` exposing the grammar as an OpenAI `custom` tool definition.
  - [ ] Introduce a `GraphConstraintSpec` (structured AST) and converter:
  - [x] Implement internal `GraphConstraint` AST and boolean interpreter in `pythonic/graph_constraints.py`.
  - [x] Implement CFG string → `GraphConstraint` parser (via Lark) as `parse_graph_constraint(...)`.
  - [x] Add converter from `GraphConstraint` to a loss function and use this as an internal “predicate genome” for planted graph tasks via:
  - [x] `GraphConstraint.evaluate_loss(...)` + `_predicate_loss(...)` loss primitives.
  - [x] `GraphLossFitnessEvaluator`, which interprets loss as fitness.
  - [x] Attaching `GraphConstraint` to `PlantingMeta.graph_constraint` for `graph_clique` and using it in planted instance generation.
  - [ ] (Optional / legacy) Continue evolving CFG-based constraints; **new experiments should prefer Pythonic constraint genomes (see below).**

- [ ] **Attributed homogeneous graph tasks (next trajectory)**
  - [x] Introduce an `AttributedGraph`‑style representation for planted graph tasks:
  - [x] Add a `NodeSchema` dataclass describing per‑graph node attribute fields (e.g. `{"weight": "int", "color": "str"}`) in `pythonic/graphs.py`.
  - [x] Extend planted graph instances to include `node_data: List[Dict[str, Any]]` and `node_schema`, while keeping the existing adjacency + `k` structure (`create_planted_graph_clique_task` + `_sample_graph_clique_instance`).
  - [x] Extend the graph CFG and `GraphConstraint` to support a **first tranche of attribute‑based predicates** over the candidate certificate:
  - [x] Simple predicates such as `all_nodes_weight_ge(k)` and `clique_same_color`.
  - [x] Wire these into both boolean and loss interpreters (`_eval_predicate`, `_predicate_loss`).
  - [x] Update the planted graph planter to **generate node attributes** consistent with the current `NodeSchema` and to ensure the planted certificate satisfies both topological and attribute predicates (by adjusting clique node weights/colours).
  - [x] Update solver prompts and demos so solvers:
  - [x] See and understand the new `node_data` / `node_schema` fields in the task input (solver system prompt + demo banners).
  - [x] Are encouraged to combine attribute filtering with graph search rather than relying on pure DFS (prompt guidance and hard‑difficulty graph demo).

- [ ] **Heterogeneous / typed graph tasks (later extension)**
  - [ ] Generalise to heterogeneous graphs with multiple node types:
    - [ ] Represent per‑node `type` tags and a mapping of `type_name -> NodeSchema`.
    - [ ] Optionally introduce simple edge metadata / `EdgeSchema` for richer constraints.
  - [ ] Extend the CFG with type‑aware predicates (e.g. `person_count >= 3`, `shared_neighbor_type("Company") >= 1`) and integrate them into the AST + interpreters.
  - [ ] Design one or two focused heterogeneous planted families (e.g. people–company interaction graphs) to exercise type‑aware reasoning.

- [ ] **Deprecate generic TaskSchemaon in favor of planted graph planner**
  - [x] Mark `TaskSchemaon` as **legacy** and stop using it in new demos and ecosystems.
  - [x] Add a `GraphPlantedTaskSchemaon` (graph-only planner) that:
    - [x] Uses the graph CFG tool to generate/mutate graph constraints via `evolve_graph_constraint_via_cfg(...)`.
    - [x] Produces `PlantedTaskSpec` instances for graph families only (currently `graph_clique`).

- [ ] **Constraint‑only oracle enforcement**
  - [x] Update the Task / Planter Schemaon prompts to:
    - [x] Explicitly require **constraint‑only** python_lambda oracles in a certifier form `C(instance, candidate) -> bool`.
    - [x] Provide clear examples of *good* (property‑based) vs *bad* (reference‑solution) oracles.
  - [x] Implement a constraint‑only oracle heuristic (e.g., `is_constraint_only_oracle`) using `ast` pattern checks to flag obvious reference solutions (e.g., direct equality with `sorted(...)`, hard‑coded outputs).
  - [x] Integrate this validator into the core oracle evaluation path so:
    - [x] Oracles that look like reference solutions are rejected at evaluation time with a clear error.
    - [ ] (Optional) A boolean `is_constraint_only` flag can be logged for analysis.

- [ ] **Deterministic planters for guaranteed‑solution instances**
  - [x] Implement a deterministic **subset‑sum / subset‑selection planter** that:
    - [x] Samples a hidden solution subset `Y`.
    - [x] Computes target property (e.g., `T = sum(Y)`).
    - [x] Adds noise/distractor elements to form the public instance `X`.
    - [x] Produces a `TaskSpec` whose oracle only checks the property (not the hidden `Y` itself).
  - [x] Wire these planters into a dedicated planted-task fitness harness so property‑based tests for planted tasks draw inputs from planted distributions rather than ad‑hoc shapes.

- [ ] **Task‑level fitness and logging**
  - [x] Extend the ecosystem to compute a **task fitness** signal based on:
    - [x] Whether the oracle passes the constraint‑only validator.
    - [x] Non‑degenerate difficulty (mixed solver success rates, not all 0 or all 1).
    - [ ] (Optional) Diversity of solver code that succeeds on the task (when available).
  - [x] Log per‑task metadata over evolutionary time, including:
    - [x] `is_constraint_only` and a scalar `task_quality` derived from average solver fitness.
    - [ ] (Optional) planted family/domain, difficulty parameters, and `generation_method` (`llm_generation`, `llm_mutation`, `deterministic_mutation`).

- [x] **Planted-task ecosystem demo**
  - [x] Add a dedicated `pythonic_planted_ecosystem_demo.py` that:
    - [x] Seeds tasks with `PlantedTaskSpec` from `create_planted_subset_sum_task(...)`.
    - [x] Uses `PlantedPythonicFitnessEvaluator` to score solver Schemaons.
    - [x] Logs per-generation solver fitness on planted certifier tasks.

- [ ] **LLM‑driven constraint evolution & novelty for graph tasks**
  - [ ] For graph planted tasks, add an LLM‑driven mutation path that:
    - [ ] Takes an existing `GraphConstraintSpec` and asks GPT‑5‑nano (via CFG) to add/remove/tweak constraints so that:
      - [ ] The task stays **constraint‑only** and solvable.
      - [ ] Standard “textbook” algorithms are discouraged/broken by design.
  - [ ] Extend task fitness for graphs to:
    - [ ] Reward tasks solved by **some but not all** solvers (novelty), not just those with avg fitness near 0.5.
    - [ ] Track the number and identities of solvers that succeed per task to encourage solver specialization.

- [ ] **Loss-based (regressive) fitness for graph tasks**
  - [x] Introduce a loss-based oracle / evaluator for graph tasks:
    - [x] Define per-predicate loss functions (e.g., `loss_clique_size`, `loss_connected`) that measure **degree of constraint violation** rather than boolean pass/fail.
    - [x] Extend the graph CFG so each constraint node maps to a **loss primitive**, not just a boolean predicate (via `GraphConstraint.evaluate_loss(...)` and `_predicate_loss(...)` in `graph_constraints.py`).
  - [x] Implement a `GraphLossSpec` (or equivalent) and interpreter that:
    - [x] Parses a CFG-generated constraint string into a composite loss function (using fuzzy AND/OR semantics, e.g., sum for AND, min for OR), implemented as `parse_graph_constraint(...)` plus `GraphConstraint.evaluate_loss(...)`.
    - [x] Computes a scalar `loss >= 0.0` for each solver output and derives fitness as `fitness = 1.0 / (1.0 + avg_loss)` in `GraphLossFitnessEvaluator`.
  - [ ] Update fitness evaluators and ecosystem loops to:
  - [x] Use continuous loss-based fitness for graph tasks in a dedicated graph ecosystem demo (`pythonic_graph_ecosystem_demo.py`).
  - [x] Add a Pythonic constraint‑genome evaluator (`GenomeGraphLossEvaluator`) that interprets arbitrary Python `evaluate_loss` functions as genomes.
  - [x] Provide a separate genome‑based ecosystem demo (`pythonic_genome_graph_ecosystem_demo.py`) that co‑evolves solvers and Python constraint genomes without relying on the CFG path.
  - [ ] Integrate loss-based fitness into the main Pythonic ecosystems (or formally designate the graph / genome ecosystems as the primary paths for graphs).
  - [ ] Log both raw loss statistics and derived fitness to disk for offline analysis, and add simple visualisation tools.

- [ ] **Pythonic constraint genomes (CFG‑free constraint evolution)**
  - [x] Introduce a `ConstraintGenome` abstraction (`constraint_genomes.py`) that wraps:
    - [x] A Python callable `evaluate_loss(nodes, node_data, adj) -> float`.
    - [x] The original source code for the evaluator (for LLM mutation and inspection).
  - [x] Implement a safe compiler `compile_constraint_genome(name, code)` that:
    - [x] Reuses the sandbox’s import allowlist and restricted builtins.
    - [x] Compiles arbitrary `evaluate_loss` functions into `ConstraintGenome` instances.
  - [x] Add an LLM‑driven mutation helper (`mutate_constraint(...)` in `constraint_mutation.py`) that:
    - [x] Takes the current genome and inferred `NodeSchema` as context.
    - [x] Emits modified `evaluate_loss` code and compiles it back into a genome.
    - [x] Conditions its difficulty adjustments on solver performance (e.g. relax when average fitness is very low; harden when fitness is high).
  - [x] Wire `ConstraintGenome` into the planted graph ecosystem via:
    - [x] `GenomeGraphLossEvaluator` (loss‑to‑fitness mapping over planted instances).
    - [x] A dedicated demo `pythonic_genome_graph_ecosystem_demo.py` that:
      - [x] Seeds a simple clique‑with‑attributes genome.
      - [x] Co‑evolves solvers (with memory) and the constraint genome across generations.
  - [ ] Explore richer genome expressiveness:
    - [ ] Arithmetic/combinatorial constraints over multiple numeric attributes (e.g. `attr1 + attr2 > attr3`).
    - [ ] Multi‑objective loss components (e.g. trade‑offs between clique size, attribute homogeneity, and other structural metrics).

---

## Phase 6 – Extended Oracles & Open‑Endedness

**Goal:** Move beyond `python_lambda` oracles toward richer, more domain‑agnostic verification while preserving practicality.

- [ ] **Executable spec oracles**
  - [ ] Support `executable_spec` oracles where reference code produces expected outputs for given inputs.
  - [ ] Extend the sandbox to run reference implementations under stricter resource limits than candidate code, if needed.

- [ ] **Equivalence and statistical tests**
  - [ ] Add `equivalence_class` oracles that reason about symmetry / invariants instead of direct equality.
  - [ ] Add `statistical_test` oracles for approximate / probabilistic tasks (e.g., distributions).

- [ ] **Prompting & evolution**
  - [ ] Extend Task Schemaon prompts to occasionally propose non‑`python_lambda` oracles.
  - [ ] Add evolution hooks that:
    - [ ] Mutate `verification_oracle` fields (e.g., from lambda → executable spec).
    - [ ] Track which oracle types correlate with useful, non‑trivial tasks.

---

## Phase 7 – Solver Memory & Evolutionary Intelligence

**Goal:** Give individual solver Schemaons **persistent, heritable memory** of successful strategies so that intelligence can accumulate over generations instead of being re‑derived from scratch each step.

- [x] **Design per‑Schemaon exemplar memory**
  - [x] Decide that “intelligence” should primarily live in **per‑Schemaon memory banks** (small lists of `(task, code)` exemplars), not in a global vector DB, to preserve diversity and allow real evolutionary selection over solver “genomes”.
  - [x] Specify that children inherit their parent’s exemplars (with optional small mutations/forgetting), so strategies can compound over time.
- [x] **Integrate memory into Pythonic solver Schemaons**
  - [x] Add a generic `MemoryAugmentedSchemaon` wrapper (in `schemaon_memory.py`) with a bounded exemplar list and simple FIFO forgetting policy (default `max_exemplars = 7`).
  - [x] Update solver generation so exemplars are injected into the **system prompt** as few‑shot “ancestor solutions” whenever `.process(...)` is called on a memory‑augmented Schemaon.
  - [x] When a solver achieves high fitness (e.g., passes all tests), append the `(task description, constraint, code)` to its memory bank via a reusable helper (e.g., `add_exemplar_if_good(...)`).
- [x] **Wire memory into evolutionary loops**
  - [x] Ensure graph and planted ecosystem demos wrap solver Schemaons with `MemoryAugmentedSchemaon` and copy exemplar memory when spawning new solver variants.
  - [ ] (Optional) Add richer logging/inspection hooks so we can trace how exemplar banks evolve per solver over time and visualise strategy lineages.

---

## Phase 8 – Tooling, Docs & Evaluation

**Goal:** Make the pythonic layer easy to use, inspect, and evaluate.

- [ ] **Developer ergonomics**
  - [ ] Add clear docstrings and type hints for all public functions.
  - [ ] Provide small, self‑contained examples in `pythonic/docs/` (e.g., “how to define a TaskSpec by hand,” “how to run the sandbox”).

- [ ] **Evaluation harnesses**
  - [ ] Add scripts/notebooks to:
    - [ ] Benchmark solver success rates across a fixed task suite.
    - [ ] Visualize evolution of tasks and solvers over generations.

- [ ] **Continuous refinement**
  - [ ] Periodically revisit this roadmap:
    - [ ] Close completed items.
    - [ ] Add new phases as we discover patterns that work well.

