## Pythonic Graph CFG Plan – Planted, Predicate-Defined Tasks

This document records the rationale for pivoting the Pythonic layer toward **planted graph problems** defined via a **context-free grammar (CFG)**, and how this ties into our open-ended, self-evolving system.

### Why Focus on Graphs?

We considered three main families (lists, grids, graphs). Following advisory feedback, we are converging on **graphs** as the primary domain for several reasons:

- **Verification asymmetry**: Many graph properties are cheap to verify (\(O(V+E)\) / \(O(V^2)\)) but expensive to solve (NP-hard or worse), which is exactly the asymmetry we want.
- **Rich constraint language**: Graphs naturally admit a wide variety of constraints: connectivity, cycles, bipartiteness, k-colorability, clique size, independent sets, paths, matchings, etc.
- **Planted structure**: It is straightforward to plant cliques, paths, or other substructures and then embed them in noisy graphs, guaranteeing solvability without revealing the “answer.”
- **LLM-friendly representation**: Instances are simple Python/JSON structures (`adjacency` matrices or adjacency lists); solutions are typically `List[int]` node IDs.
- **Scalable difficulty**: Increasing nodes/edges, clique size, or density provides a largely monotone increase in difficulty compared to list problems where scaling is subtler.

In short, graphs sit in the “Goldilocks zone” for our purposes.

### Why a Context-Free Grammar (CFG) for Graph Constraints?

We want **Task Generators** (Schemaons) to evolve not just instances, but the **definitions of graph problems** themselves:

- Instead of always solving “find a clique of size \(k\)”, we want evolving tasks like:
  - “Find a clique of size at least 5 **in a graph with max degree \< 10 and that is connected**.”
  - “Find a path of length \(\geq L\) in a graph that is bipartite and has at most 3 components.”

Unconstrained natural language is too fragile for this; raw Python lambdas are too opaque. We want:

- **Syntactic safety**: Every generated constraint string should be valid by construction.
- **Structured semantics**: We can parse a constraint string into a tree/AST we can reason about, mutate, and compile into loss functions or oracles.

This is exactly what a CFG gives us:

- The **grammar** defines the legal space of constraint expressions.
- The **LLM** (via OpenAI CFG tooling) explores paths through this grammar when generating or mutating problems.
- Our code interprets the resulting string as a structured constraint specification.

### Two-Tier Graph Grammar (Logic + Domain)

Following the advisory guidance, we will organize the grammar into:

- **Tier 1 – Logic skeleton** (domain-agnostic):
  - Combinators like `AND`, `OR`, `NOT`.
  - Recursive structure: `FORMULA -> FORMULA "and" FORMULA | FORMULA "or" FORMULA | "not" FORMULA | ATOM`.
- **Tier 2 – Graph domain atoms**:
  - Predicates such as:
    - `connected`
    - `acyclic`
    - `bipartite`
    - `k_colorable(k)`
    - `max_degree < d`
    - `clique_size >= k`
    - `independent_set_size >= k`
    - `path_length >= L`

The advisory council’s example “Graph CFG” is our starting point; we will adapt it to the OpenAI Lark-based CFG format and our internal naming.

### Role of the CFG in the System

The CFG does **not** directly enforce boolean or loss-based fitness. Instead:

- The CFG defines the **language of constraints** describing what it means for a candidate solution to be good.
- We parse the CFG output into a `GraphConstraintSpec` (a structured AST).
- We then compile that `GraphConstraintSpec` into:
  - A **boolean oracle** (for strict pass/fail checks), and/or
  - A **loss function** that measures *how far* a candidate is from satisfying the constraints.

In other words, the CFG is the **front-end grammar**; the Pythonic layer is the **back-end interpreter** that turns parsed constraints into executable evaluation logic.

### Deprecating Generic TaskSchemaon

Previously we allowed generic, LLM-defined `TaskSpec`s via `TaskSchemaon`. Given the new direction:

- We will treat `TaskSchemaon` as **legacy** for exploratory use only.
- All new open-ended, evolutionary experiments will:
  - Use **planted graph tasks** (`PlantedTaskSpec`) generated/mutated via a graph-specific Schemaon.
  - Drive task variation through the **graph CFG** and `GraphConstraintSpec`, not arbitrary text prompts.

This keeps the problem space focused and makes it much easier to reason about and debug task evolution.

