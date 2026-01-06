"""Graph constraint language and AST for planted graph tasks.

This module is the first implementation step for the
**Graph‑focused CFG problem generator** in the pythonic roadmap:

- We define a **single, graph‑only constraint language** (logic + atoms)
  intended to be driven by a Lark CFG on the LLM side.
- We provide an internal, structured representation (`GraphConstraint`)
  that the rest of the pythonic layer can use as the "predicate genome"
  for planted graph tasks.
- We implement a boolean interpreter over this AST so constraints can be
  evaluated against a graph instance and a candidate certificate
  (typically a list of node indices).

Later phases will:

- Wire this grammar into an OpenAI CFG tool.
- Add a loss‑based interpreter that maps constraints to continuous loss
  functions instead of pure booleans (see `pythonic-loss-based-fitness.md`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Literal, Sequence, Union

try:  # Optional dependency, required only for CFG parsing.
    from lark import Lark, Transformer, v_args  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - handled gracefully in parse helper.
    Lark = None  # type: ignore[assignment]
    Transformer = object  # type: ignore[assignment]
    v_args = lambda *_, **__: (lambda f: f)  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Public grammar definition (Lark-style, not yet parsed here)
# ---------------------------------------------------------------------------

# NOTE: This grammar is intentionally small and focused on the subset of
# predicates we plan to support first (primarily clique‑style tasks).
# It is designed to be compatible with OpenAI's Lark-based CFG tooling,
# and is also used locally via `lark` to parse constraint strings into
# a `GraphConstraint` AST.

GRAPH_CONSTRAINT_GRAMMAR_LARK: str = r"""
    // ---------- Start ----------
    start: formula

    // ---------- Logical structure ----------
    // We bias toward conjunctions at the top level so that
    // evolved constraints tend to *accumulate* requirements
    // rather than collapsing into a single easy disjunct.
    ?formula: and_clause

    and_clause: or_clause ("and" or_clause)*
    or_clause: unary ("or" unary)*

    ?unary: "not" unary              -> not_expr
          | atom
          | "(" formula ")"

    // ---------- Atoms ----------
    ?atom: predicate

    ?predicate: simple_pred
             | param_pred

    simple_pred: "connected"         -> connected_pred
               | "acyclic"           -> acyclic_pred
               | "bipartite"         -> bipartite_pred
               | "clique_same_color" -> clique_same_color

    param_pred: "clique_size" ">=" INT          -> clique_ge
              | "independent_set_size" ">=" INT -> indep_ge
              | "path_length" ">=" INT          -> path_ge
              | "max_degree" "<" INT            -> maxdeg_lt
              | "component_count" "==" INT      -> components_eq
              | "all_nodes_weight" ">=" INT     -> all_nodes_weight_ge

    // ---------- Terminals ----------
    INT: /[0-9]+/

    %import common.WS
    %ignore WS
"""


# ---------------------------------------------------------------------------
# AST for graph constraints
# ---------------------------------------------------------------------------

PredicateName = Literal[
    "connected",
    "acyclic",
    "bipartite",
    "clique_size_ge",
    "independent_set_size_ge",
    "path_length_ge",
    "max_degree_lt",
    "component_count_eq",
    # Attribute-aware predicates (first tranche):
    # - all_nodes_weight_ge(k): every candidate node has weight >= k
    # - clique_same_color: all candidate nodes share the same color string.
    "all_nodes_weight_ge",
    "clique_same_color",
]


@dataclass(frozen=True)
class GraphPredicate:
    """Atomic graph predicate, optionally with an integer parameter.

    Semantics (over an input graph adjacency matrix and certificate):

    - `connected`:
        The subgraph induced by the candidate nodes is connected.
    - `acyclic`:
        The induced subgraph has no cycles.
    - `bipartite`:
        The induced subgraph is bipartite.
    - `clique_size_ge(k)`:
        The candidate forms a clique of size at least `k`.
    - `independent_set_size_ge(k)`:
        The candidate nodes form an independent set of size >= `k`.
    - `path_length_ge(k)`:
        Interprets the candidate as an ordered path; its length
        (number of edges) is at least `k`.
    - `max_degree_lt(k)`:
        The induced subgraph has maximum degree strictly less than `k`.
    - `component_count_eq(k)`:
        The induced subgraph has exactly `k` connected components.
    """

    name: PredicateName
    param: int | None = None


@dataclass(frozen=True)
class GraphConstraint:
    """Base class for all graph constraint AST nodes.

    The interpreters accept:
    - `adjacency`: full graph adjacency matrix.
    - `candidate_nodes`: indices of the certificate nodes.
    - `node_data`: optional list of per-node metadata dicts, used by
      attribute-based predicates when available.
    """

    def evaluate_bool(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> bool:
        """Evaluate this constraint as a pure boolean."""

        raise NotImplementedError

    def evaluate_loss(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> float:
        """Evaluate this constraint as a non-negative loss."""

        raise NotImplementedError


@dataclass(frozen=True)
class PredicateNode(GraphConstraint):
    predicate: GraphPredicate

    def evaluate_bool(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> bool:
        return _eval_predicate(self.predicate, adjacency, candidate_nodes, node_data)

    def evaluate_loss(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> float:
        return _predicate_loss(self.predicate, adjacency, candidate_nodes, node_data)


@dataclass(frozen=True)
class AndNode(GraphConstraint):
    left: GraphConstraint
    right: GraphConstraint

    def evaluate_bool(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> bool:
        return self.left.evaluate_bool(adjacency, candidate_nodes, node_data) and self.right.evaluate_bool(
            adjacency, candidate_nodes, node_data
        )

    def evaluate_loss(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> float:
        # Fuzzy AND: sum of penalties.
        return self.left.evaluate_loss(adjacency, candidate_nodes, node_data) + self.right.evaluate_loss(
            adjacency, candidate_nodes, node_data
        )


@dataclass(frozen=True)
class OrNode(GraphConstraint):
    left: GraphConstraint
    right: GraphConstraint

    def evaluate_bool(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> bool:
        return self.left.evaluate_bool(adjacency, candidate_nodes, node_data) or self.right.evaluate_bool(
            adjacency, candidate_nodes, node_data
        )

    def evaluate_loss(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> float:
        # Fuzzy OR: minimum of penalties (satisfying either side yields 0).
        return min(
            self.left.evaluate_loss(adjacency, candidate_nodes, node_data),
            self.right.evaluate_loss(adjacency, candidate_nodes, node_data),
        )


@dataclass(frozen=True)
class NotNode(GraphConstraint):
    inner: GraphConstraint

    def evaluate_bool(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> bool:
        return not self.inner.evaluate_bool(adjacency, candidate_nodes, node_data)

    def evaluate_loss(
        self,
        adjacency: Sequence[Sequence[int]],
        candidate_nodes: Sequence[int],
        node_data: Sequence[dict[str, Any]] | None = None,
    ) -> float:
        # Simple complement-style loss:
        # - If the inner constraint is violated (loss > 0), NOT(inner) is satisfied => 0.
        # - If the inner constraint is perfectly satisfied (loss == 0), NOT(inner) is violated => 1.
        inner_loss = self.inner.evaluate_loss(adjacency, candidate_nodes, node_data)
        return 0.0 if inner_loss > 0.0 else 1.0


ConstraintTree = Union[PredicateNode, AndNode, OrNode, NotNode]


# ---------------------------------------------------------------------------
# Lark-based parser: CFG string -> GraphConstraint AST
# ---------------------------------------------------------------------------


@v_args(inline=True)  # type: ignore[misc]
class _GraphConstraintTransformer(Transformer):  # type: ignore[misc]
    """Lark transformer that produces a `GraphConstraint` tree."""

    def start(self, formula: GraphConstraint) -> GraphConstraint:  # type: ignore[override]
        return formula

    def or_clause(self, first: GraphConstraint, *rest: GraphConstraint) -> GraphConstraint:  # type: ignore[override]
        node: GraphConstraint = first
        for child in rest:
            node = OrNode(node, child)
        return node

    def and_clause(self, first: GraphConstraint, *rest: GraphConstraint) -> GraphConstraint:  # type: ignore[override]
        node: GraphConstraint = first
        for child in rest:
            node = AndNode(node, child)
        return node

    def not_expr(self, inner: GraphConstraint) -> GraphConstraint:  # type: ignore[override]
        return NotNode(inner)

    # --- simple predicates ---

    def connected_pred(self) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(GraphPredicate(name="connected"))

    def acyclic_pred(self) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(GraphPredicate(name="acyclic"))

    def bipartite_pred(self) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(GraphPredicate(name="bipartite"))

    def clique_same_color(self) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(GraphPredicate(name="clique_same_color"))

    # --- parameterised predicates ---

    def clique_ge(self, n_tok) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(GraphPredicate(name="clique_size_ge", param=int(str(n_tok))))

    def indep_ge(self, n_tok) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(
            GraphPredicate(name="independent_set_size_ge", param=int(str(n_tok)))
        )

    def path_ge(self, n_tok) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(GraphPredicate(name="path_length_ge", param=int(str(n_tok))))

    def maxdeg_lt(self, n_tok) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(GraphPredicate(name="max_degree_lt", param=int(str(n_tok))))

    def components_eq(self, n_tok) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(
            GraphPredicate(name="component_count_eq", param=int(str(n_tok)))
        )

    def all_nodes_weight_ge(self, n_tok) -> GraphConstraint:  # type: ignore[override]
        return PredicateNode(
            GraphPredicate(name="all_nodes_weight_ge", param=int(str(n_tok)))
        )


_GRAPH_CONSTRAINT_PARSER: Lark | None
if Lark is not None:  # type: ignore[truthy-function]
    _GRAPH_CONSTRAINT_PARSER = Lark(
        GRAPH_CONSTRAINT_GRAMMAR_LARK,
        start="start",
        parser="lalr",
    )
else:  # pragma: no cover - lark not installed
    _GRAPH_CONSTRAINT_PARSER = None


def parse_graph_constraint(text: str) -> GraphConstraint:
    """Parse a constraint string using the graph CFG into an AST.

    Parameters
    ----------
    text:
        Constraint expression such as:
        - ``\"clique_size >= 3\"``
        - ``\"connected and clique_size >= 4\"``
        - ``\"connected and (clique_size >= 4 or independent_set_size >= 5)\"``.

    Returns
    -------
    GraphConstraint
        The root of the constraint AST.

    Raises
    ------
    RuntimeError
        If `lark` is not installed.
    lark.exceptions.LarkError
        If the string does not conform to the grammar.
    """

    if _GRAPH_CONSTRAINT_PARSER is None:
        raise RuntimeError(
            "lark is required to parse graph constraints but is not installed. "
            "Install it in your environment (e.g., `pip install lark`) and try again."
        )

    tree = _GRAPH_CONSTRAINT_PARSER.parse(text)
    transformer = _GraphConstraintTransformer()
    result = transformer.transform(tree)
    if not isinstance(result, GraphConstraint):
        # pragma: no cover - defensive; transformer should always return GraphConstraint.
        raise TypeError(f"Expected GraphConstraint from transformer, got {type(result)!r}")
    return result


# ---------------------------------------------------------------------------
# Constraint analysis helpers
# ---------------------------------------------------------------------------


def infer_min_clique_size(constraint: GraphConstraint, default: int) -> int:
    """Infer a conservative minimum clique size required by a constraint.

    This helper inspects the constraint AST and extracts requirements from
    any ``clique_size >= k`` predicates it contains.

    The intent is to keep planting metadata (e.g. ``PlantingMeta.clique_size``)
    consistent with the *hardest* clique-size requirement implied by the
    constraint, while remaining conservative and monotonic:

    - If there are *no* explicit ``clique_size >= k`` predicates, we return
      ``default`` unchanged.
    - For conjunctions (``A and B``) we take the **maximum** of the inferred
      sizes from each side.
    - For disjunctions (``A or B``) we take the **minimum**, since satisfying
      either side is enough.
    - For negations (``not X``) we currently fall back to ``default`` as a
      conservative choice, since interpreting requirements under negation is
      subtle and not needed for current demos.
    - We never *reduce* the size below ``default``; this keeps difficulty
      roughly monotone across generations.
    """

    def _helper(node: GraphConstraint) -> int:
        if isinstance(node, PredicateNode):
            if node.predicate.name == "clique_size_ge" and node.predicate.param is not None:
                return int(node.predicate.param)
            return default
        if isinstance(node, AndNode):
            left_k = _helper(node.left)
            right_k = _helper(node.right)
            return max(left_k, right_k)
        if isinstance(node, OrNode):
            left_k = _helper(node.left)
            right_k = _helper(node.right)
            return min(left_k, right_k)
        if isinstance(node, NotNode):
            # Negation is tricky to interpret; keep the incoming default.
            return default
        # Fallback for any future node types.
        return default

    inferred = _helper(constraint)
    return max(default, inferred)


def infer_min_weight(constraint: GraphConstraint, default: int | None = None) -> int | None:
    """Infer a conservative minimum node weight required by a constraint.

    This helper looks for ``all_nodes_weight >= k`` predicates anywhere
    in the tree. For now we:

    - Take the maximum k seen under conjunctions and disjunctions.
    - Ignore negation structure (we err on the side of making planted
      certificates *heavier* than strictly necessary).
    """

    def _helper(node: GraphConstraint, current: int | None) -> int | None:
        if isinstance(node, PredicateNode):
            if node.predicate.name == "all_nodes_weight_ge" and node.predicate.param is not None:
                k = int(node.predicate.param)
                return max(current, k) if current is not None else k
            return current
        if isinstance(node, AndNode) or isinstance(node, OrNode):
            left = _helper(node.left, current)
            right = _helper(node.right, left)
            return right
        if isinstance(node, NotNode):
            return _helper(node.inner, current)
        return current

    inferred = _helper(constraint, default)
    return inferred


def requires_clique_same_color(constraint: GraphConstraint) -> bool:
    """Return True if the tree contains a `clique_same_color` predicate."""

    def _helper(node: GraphConstraint) -> bool:
        if isinstance(node, PredicateNode):
            return node.predicate.name == "clique_same_color"
        if isinstance(node, AndNode) or isinstance(node, OrNode):
            return _helper(node.left) or _helper(node.right)
        if isinstance(node, NotNode):
            return _helper(node.inner)
        return False

    return _helper(constraint)


def _make_clique_adjacency(k: int) -> list[list[int]]:
    """Construct an adjacency matrix for a k-clique (no self-loops)."""

    if k <= 0:
        return []
    adj = [[0 for _ in range(k)] for _ in range(k)]
    for i in range(k):
        for j in range(i + 1, k):
            adj[i][j] = 1
            adj[j][i] = 1
    return adj


def is_constraint_satisfiable_for_clique(constraint: GraphConstraint, clique_size: int) -> bool:
    """Check if a constraint is satisfiable by a planted clique of given size.

    We interpret this in the semantics of the current planted graph tasks:

    - The certificate is always a list of nodes that forms a *clique* of size
      ``clique_size`` in the underlying graph.
    - The constraint is evaluated only on the induced subgraph of those nodes.

    To avoid hand-coding logical cases for each predicate, we construct a
    canonical k-clique adjacency matrix and simply call
    ``constraint.evaluate_bool`` on ``nodes = range(k)``. If it returns True
    there exists at least one graph (the clique itself) satisfying both the
    planted-certificate semantics and the constraint.

    This is intentionally conservative but robust:

    - Impossible combinations like ``acyclic and clique_size >= 3`` or
      ``independent_set_size >= 2 and clique_size >= 2`` will correctly
      evaluate to False for all k.
    - More complex logical formulas (AND/OR/NOT chains) are handled naturally
      via the existing boolean interpreter.
    """

    k = int(clique_size)
    if k <= 0:
        return False

    # Build a canonical k-clique along with simple per-node attributes that are
    # maximally permissive for the current attribute-aware predicates. This
    # allows `evaluate_bool` to return True for constraints that rely on
    # `all_nodes_weight_ge` or `clique_same_color`, instead of incorrectly
    # treating them as unsatisfiable due to missing node_data.
    adj = _make_clique_adjacency(k)
    nodes = list(range(k))
    node_data = [
        {
            # High weight so that any reasonable `all_nodes_weight_ge` threshold
            # can be satisfied during this satisfiability probe.
            "weight": 10,
            # Uniform colour so that `clique_same_color` holds.
            "color": "red",
        }
        for _ in range(k)
    ]
    return constraint.evaluate_bool(adj, nodes, node_data=node_data)


# ---------------------------------------------------------------------------
# Predicate evaluation helpers (boolean semantics)
# ---------------------------------------------------------------------------

def _eval_predicate(
    pred: GraphPredicate,
    adjacency: Sequence[Sequence[int]],
    candidate_nodes: Sequence[int],
    node_data: Sequence[dict[str, Any]] | None = None,
) -> bool:
    """Evaluate a single atomic predicate over the induced subgraph."""

    # Normalise candidate to a list of distinct ints within range.
    n = len(adjacency)
    nodes = sorted(set(int(v) for v in candidate_nodes if 0 <= int(v) < n))
    if not nodes:
        # Empty certificate typically fails all interesting predicates.
        return False

    if pred.name == "connected":
        return _is_connected(adjacency, nodes)
    if pred.name == "acyclic":
        return _is_acyclic(adjacency, nodes)
    if pred.name == "bipartite":
        return _is_bipartite(adjacency, nodes)
    if pred.name == "clique_size_ge":
        k = int(pred.param or 0)
        return len(nodes) >= k and _is_clique(adjacency, nodes)
    if pred.name == "independent_set_size_ge":
        k = int(pred.param or 0)
        return len(nodes) >= k and _is_independent_set(adjacency, nodes)
    if pred.name == "path_length_ge":
        k = int(pred.param or 0)
        return _is_path_of_length_at_least(adjacency, nodes, k)
    if pred.name == "max_degree_lt":
        k = int(pred.param or 0)
        return _max_degree(adjacency, nodes) < k
    if pred.name == "component_count_eq":
        k = int(pred.param or 0)
        return _component_count(adjacency, nodes) == k

    if pred.name == "all_nodes_weight_ge":
        # Attribute-based: every candidate node must have weight >= k.
        if node_data is None:
            return False
        k = int(pred.param or 0)
        for v in nodes:
            meta = node_data[v] if 0 <= v < len(node_data) else {}
            w = meta.get("weight")
            if not isinstance(w, (int, float)) or w < k:
                return False
        return True
    if pred.name == "clique_same_color":
        # All candidate nodes must share the same 'color' value.
        if node_data is None:
            return False
        colors = []
        for v in nodes:
            meta = node_data[v] if 0 <= v < len(node_data) else {}
            colors.append(meta.get("color"))
        if not colors:
            return False
        first = colors[0]
        return all(c == first for c in colors)

    # pragma: no cover - defensive; should not happen if PredicateName is exhaustive.
    raise ValueError(f"Unknown predicate name: {pred.name!r}")


def _predicate_loss(
    pred: GraphPredicate,
    adjacency: Sequence[Sequence[int]],
    candidate_nodes: Sequence[int],
    node_data: Sequence[dict[str, Any]] | None = None,
) -> float:
    """Loss primitive for a single atomic predicate.

    The general pattern is:
    - 0.0 if the predicate is satisfied.
    - A positive value indicating "distance" from satisfaction otherwise.
    """

    n = len(adjacency)
    nodes = sorted(set(int(v) for v in candidate_nodes if 0 <= int(v) < n))
    if not nodes:
        # Empty candidate is maximally uninformative; penalise by 1 by default,
        # or by the requested size parameter when available.
        if pred.param is not None:
            return float(max(1, int(pred.param)))
        return 1.0

    if pred.name == "connected":
        # Number of extra components beyond 1.
        components = _component_count(adjacency, nodes)
        return float(max(0, components - 1))

    if pred.name == "acyclic":
        # 0 if acyclic, 1 if at least one cycle exists.
        return 0.0 if _is_acyclic(adjacency, nodes) else 1.0

    if pred.name == "bipartite":
        # 0 if bipartite, 1 otherwise.
        return 0.0 if _is_bipartite(adjacency, nodes) else 1.0

    if pred.name == "clique_size_ge":
        k = int(pred.param or 0)
        # Penalty for being too small, plus number of missing edges in induced subgraph.
        size_penalty = max(0, k - len(nodes))
        missing_edges = _missing_edges_in_induced_subgraph(adjacency, nodes)
        return float(size_penalty + missing_edges)

    if pred.name == "independent_set_size_ge":
        k = int(pred.param or 0)
        size_penalty = max(0, k - len(nodes))
        # Count edges present between nodes that should be independent.
        edges_present = _edges_in_induced_subgraph(adjacency, nodes)
        return float(size_penalty + edges_present)

    if pred.name == "path_length_ge":
        k = int(pred.param or 0)
        # Interpret candidate_nodes as an ordered path. Count contiguous valid edges
        # until the first break; penalise for missing length and for a broken edge.
        if len(candidate_nodes) < 2:
            return float(max(1, k))
        length = 0
        broken = False
        for u, v in zip(candidate_nodes, candidate_nodes[1:]):
            u_i, v_i = int(u), int(v)
            if not (0 <= u_i < n and 0 <= v_i < n and adjacency[u_i][v_i]):
                broken = True
                break
            length += 1
        length_penalty = max(0, k - length)
        broken_penalty = 1 if broken else 0
        return float(length_penalty + broken_penalty)

    if pred.name == "max_degree_lt":
        k = int(pred.param or 0)
        max_deg = _max_degree(adjacency, nodes)
        # 0 if max_deg < k, else how far above the threshold we are (at least 1).
        return float(0 if max_deg < k else (max_deg - k + 1))

    if pred.name == "component_count_eq":
        k = int(pred.param or 0)
        components = _component_count(adjacency, nodes)
        return float(abs(components - k))

    if pred.name == "all_nodes_weight_ge":
        # Sum of deficits for nodes whose weight is below k.
        if node_data is None:
            return float(len(nodes) or 1)
        k = int(pred.param or 0)
        penalty = 0.0
        for v in nodes:
            meta = node_data[v] if 0 <= v < len(node_data) else {}
            w = meta.get("weight")
            if not isinstance(w, (int, float)):
                penalty += float(k or 1)
            elif w < k:
                penalty += float(k - w)
        return penalty
    if pred.name == "clique_same_color":
        # 0 if all colors equal, else number of nodes not matching the
        # majority color (simple disagreement count).
        if node_data is None or not nodes:
            return float(len(nodes) or 1)
        colors: list[Any] = []
        for v in nodes:
            meta = node_data[v] if 0 <= v < len(node_data) else {}
            colors.append(meta.get("color"))
        # Count most common color.
        from collections import Counter  # local import to avoid global dependency

        counts = Counter(colors)
        most_common_color, most_common_count = counts.most_common(1)[0]
        # If color is None everywhere, treat as violation.
        if most_common_color is None:
            return float(len(nodes))
        return float(len(nodes) - most_common_count)

    # pragma: no cover - defensive; should not happen if PredicateName is exhaustive.
    raise ValueError(f"Unknown predicate name for loss: {pred.name!r}")


def _neighbors(adjacency: Sequence[Sequence[int]], v: int) -> List[int]:
    row = adjacency[v]
    return [u for u, w in enumerate(row) if w]


def _induced_neighbors(
    adjacency: Sequence[Sequence[int]],
    v: int,
    nodes_set: set[int],
) -> List[int]:
    return [u for u in _neighbors(adjacency, v) if u in nodes_set]


def _is_connected(adjacency: Sequence[Sequence[int]], nodes: Sequence[int]) -> bool:
    nodes_set = set(nodes)
    start = next(iter(nodes_set))
    seen: set[int] = set()
    stack = [start]
    while stack:
        v = stack.pop()
        if v in seen:
            continue
        seen.add(v)
        for u in _induced_neighbors(adjacency, v, nodes_set):
            if u not in seen:
                stack.append(u)
    return seen == nodes_set


def _component_count(adjacency: Sequence[Sequence[int]], nodes: Sequence[int]) -> int:
    nodes_set = set(nodes)
    remaining = set(nodes_set)
    components = 0
    while remaining:
        components += 1
        start = next(iter(remaining))
        stack = [start]
        while stack:
            v = stack.pop()
            if v not in remaining:
                continue
            remaining.remove(v)
            for u in _induced_neighbors(adjacency, v, nodes_set):
                if u in remaining:
                    stack.append(u)
    return components


def _is_acyclic(adjacency: Sequence[Sequence[int]], nodes: Sequence[int]) -> bool:
    """Detect cycles in the induced subgraph via DFS."""

    nodes_set = set(nodes)
    visited: set[int] = set()

    def dfs(v: int, parent: int | None) -> bool:
        visited.add(v)
        for u in _induced_neighbors(adjacency, v, nodes_set):
            if u == parent:
                continue
            if u in visited or dfs(u, v):
                return True
        return False

    for v in nodes:
        if v not in visited:
            if dfs(v, None):
                return False
    return True


def _is_bipartite(adjacency: Sequence[Sequence[int]], nodes: Sequence[int]) -> bool:
    """Check bipartiteness of induced subgraph via BFS colouring."""

    nodes_set = set(nodes)
    color: dict[int, int] = {}

    for start in nodes:
        if start in color:
            continue
        color[start] = 0
        queue = [start]
        while queue:
            v = queue.pop(0)
            for u in _induced_neighbors(adjacency, v, nodes_set):
                if u not in color:
                    color[u] = 1 - color[v]
                    queue.append(u)
                elif color[u] == color[v]:
                    return False
    return True


def _is_clique(adjacency: Sequence[Sequence[int]], nodes: Sequence[int]) -> bool:
    nodes_list = list(nodes)
    k = len(nodes_list)
    for i in range(k):
        u = nodes_list[i]
        for j in range(i + 1, k):
            v = nodes_list[j]
            if not adjacency[u][v]:
                return False
    return True


def _missing_edges_in_induced_subgraph(
    adjacency: Sequence[Sequence[int]],
    nodes: Sequence[int],
) -> int:
    nodes_list = list(nodes)
    k = len(nodes_list)
    missing = 0
    for i in range(k):
        u = nodes_list[i]
        for j in range(i + 1, k):
            v = nodes_list[j]
            if not adjacency[u][v]:
                missing += 1
    return missing


def _edges_in_induced_subgraph(
    adjacency: Sequence[Sequence[int]],
    nodes: Sequence[int],
) -> int:
    nodes_list = list(nodes)
    k = len(nodes_list)
    edges = 0
    for i in range(k):
        u = nodes_list[i]
        for j in range(i + 1, k):
            v = nodes_list[j]
            if adjacency[u][v]:
                edges += 1
    return edges


def _is_independent_set(adjacency: Sequence[Sequence[int]], nodes: Sequence[int]) -> bool:
    nodes_list = list(nodes)
    k = len(nodes_list)
    for i in range(k):
        u = nodes_list[i]
        for j in range(i + 1, k):
            v = nodes_list[j]
            if adjacency[u][v]:
                return False
    return True


def _is_path_of_length_at_least(
    adjacency: Sequence[Sequence[int]],
    ordered_nodes: Sequence[int],
    k: int,
) -> bool:
    if len(ordered_nodes) < 2:
        return False
    # Interpret candidate as an ordered path; allow repeated nodes only
    # insofar as they respect edges.
    length = 0
    for u, v in zip(ordered_nodes, ordered_nodes[1:]):
        if not adjacency[u][v]:
            return False
        length += 1
    return length >= k


def _max_degree(adjacency: Sequence[Sequence[int]], nodes: Sequence[int]) -> int:
    nodes_set = set(nodes)
    return max(
        (len(_induced_neighbors(adjacency, v, nodes_set)) for v in nodes_set),
        default=0,
    )


# ---------------------------------------------------------------------------
# Convenience builders
# ---------------------------------------------------------------------------

def make_clique_constraint(k: int) -> PredicateNode:
    """Convenience helper: `clique_size >= k`."""

    return PredicateNode(GraphPredicate(name="clique_size_ge", param=int(k)))


def make_connected_and_clique_constraint(k: int) -> AndNode:
    """`connected and clique_size >= k`.

    This is a useful default for planted clique tasks where we expect the
    candidate to induce a single connected component.
    """

    return AndNode(
        left=PredicateNode(GraphPredicate(name="connected")),
        right=PredicateNode(GraphPredicate(name="clique_size_ge", param=int(k))),
    )


__all__ = [
    "GRAPH_CONSTRAINT_GRAMMAR_LARK",
    "PredicateName",
    "GraphPredicate",
    "GraphConstraint",
    "PredicateNode",
    "AndNode",
    "OrNode",
    "NotNode",
    "ConstraintTree",
    "parse_graph_constraint",
    "infer_min_clique_size",
    "make_clique_constraint",
    "make_connected_and_clique_constraint",
]

