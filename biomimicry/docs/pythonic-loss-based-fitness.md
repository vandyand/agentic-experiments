## Pythonic Loss-Based Fitness – From Boolean Oracles to Continuous Signals

This document explains why and how we will move from **boolean pass/fail oracles** to **loss-based (regressive) fitness** for graph tasks defined via our CFG.

### Boolean Oracles vs Loss Functions

So far, our Pythonic layer has treated oracles as:

- `check(candidate, instance) -> bool`

This is simple and safe but produces a **binary** signal:

- `True` → full credit
- `False` → zero credit

This is a **cliff-shaped** landscape: a solver gets no information about *how close* a candidate was to satisfying the constraints.

The advisory council recommends moving to **loss functions**:

- `loss(candidate, instance) -> float` with:
  - `loss == 0.0` meaning “perfectly satisfies the constraints”
  - `loss > 0.0` indicating **degree of violation**

This creates a **valley-shaped** landscape where solvers can get partial credit and more nuanced feedback.

### Loss-Based Interpretation of CFG Predicates

Given a graph constraint produced by the CFG, e.g.:

```text
connected and clique_size >= 5
```

we can interpret each atomic predicate as a **loss primitive**:

- `connected`:
  - `loss_connected(graph, candidate)`:
    - Measure how “far” the candidate-induced subgraph is from being connected (e.g., number of extra components beyond 1).
- `clique_size >= k`:
  - `loss_clique_size(graph, candidate, k)`:
    - Count missing edges in the induced subgraph (structure violation).
    - Add a penalty if `len(candidate) < k` (size too small).

Instead of:

- `check_connected(...) and check_clique_size(...) -> bool`

we build:

```python
def task_loss(graph, candidate):
    loss_conn = loss_connected(graph, candidate)
    loss_clique = loss_clique_size(graph, candidate, k=5)
    return loss_conn + loss_clique  # 0.0 = perfect, >0.0 = violations
```

The CFG string defines the **structure** of this composite loss; our interpreter implements the actual numeric penalties.

### Fuzzy Logic: Combining Losses for AND/OR

We can map logical connectives to “fuzzy” loss combinators:

- For `A AND B`:
  - Boolean: `check_A and check_B`
  - Loss: `loss_A + loss_B` (sum of penalties)
- For `A OR B`:
  - Boolean: `check_A or check_B`
  - Loss: `min(loss_A, loss_B)` (satisfying either side yields 0.0)

Thus, a full CFG expression like:

```text
connected and (clique_size >= 5 or independent_set_size >= 7)
```

becomes a **nested loss function** with AND/OR semantics implemented via `+` and `min`.

### Fitness from Loss

Once we have a scalar `loss >= 0.0`, we can map it to a bounded fitness value \(\in (0, 1]\), for example:

```python
fitness = 1.0 / (1.0 + loss)
```

- `loss = 0.0` → `fitness = 1.0` (perfect solution)
- `loss = 9.0` → `fitness ≈ 0.10`

This continuous signal:

- Rewards solvers that get “closer,” even if they don’t fully satisfy all constraints.
- Allows us to compare solvers meaningfully when **no one** achieves a perfect solution.
- Coexists nicely with boolean checks (we can still expose pass/fail if needed).

### Relationship to Planted Solutions

Our planted approach guarantees that:

- At least **one** candidate exists with `loss == 0.0` (the planted structure).

However, **loss functions do not need to know the planted answer**:

- They check properties of the candidate (phenotypic evaluation), not whether it matches a specific hidden solution.
- If a solver finds a *different* valid clique than the one we planted, `loss == 0.0` and the solver gets full credit.

This maintains the **open-ended, constraint-only** philosophy:

- The planted answer exists as a **guarantee of satisfiability**, not as a reference solution for comparison.

### Why This Enhances the System

- **Richer fitness**:
  - Solvers can improve gradually (lower loss over time) instead of needing to “jump” from total failure to full success.
- **Hard optimization landscapes**:
  - Even when zero-loss solutions are rare or hard to find, we can rank solvers by their loss, preserving useful signal.
- **Compatibility with complex outputs**:
  - Loss functions can score complex solution objects (graphs, grids, nested JSON) without requiring a single scalar “answer.”

In summary, the CFG defines **what** constraints exist; the loss-based interpreter defines **how strongly** a candidate satisfies them. Together they give us a continuous, expressive fitness landscape over planted graph tasks.

