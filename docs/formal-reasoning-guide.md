## Formal Reasoning Guide (KBpedia + RDFLib + Agents)

**Goal**: Explain how the `FormalReasoner` works (rdflib + KBpedia), how to
configure it, and how agents can "plug in" via the existing
`AgentPersona` framework and JSON-schema-style tools.

This guide supersedes the older `formal-kb-setup.md` notes about the
`owlready2` implementation. The current, canonical implementation lives
in `formal_reasoner.py` and is rdflib-based.

---

## 1. Architecture Overview

- **Backend library**: `rdflib`
- **Data formats**: RDF/XML (`.owl`, `.rdf`, `.xml`), Turtle (`.ttl`),
  Notation3 (`.n3`), N-Triples (`.nt`)
- **Primary ontology**: KBpedia reference concepts (N3) under
  `data/formal/`, e.g.:
  - `data/formal/kbpedia_reference_concepts.n3`
- **Python API**: `FormalReasoner` in `formal_reasoner.py`, exposing:
  - `is_a(entity: str, cls: str) -> bool`
  - `ancestors(cls: str) -> list[str]`
  - `descendants(cls: str) -> list[str]`
  - `entails(subject: str, predicate: str, obj: str) -> bool`
- **Agent integration**:
  - `FormalReasoningPersona` in `agent_persona.py` (message-based)
  - Optional JSON-schema capability wrapper (described below)

If the configured KB file is missing or invalid, `FormalReasoner`
falls back to a tiny demo ontology in-memory:

- `demo:Animal`
- `demo:Mammal  rdfs:subClassOf  demo:Animal`
- `demo:Human   rdfs:subClassOf  demo:Mammal`

---

## 2. Configuration & Data Layout

### 2.1 Files and paths

- **Formal KB directory**:
  - `data/formal/`
- **Typical KBpedia files** (already used in this repo):
  - `data/formal/kbpedia_reference_concepts.n3`
  - (optionally) other KBpedia linkage / inference files if desired.

### 2.2 Environment variables

`FormalReasoner` uses a simple config dataclass `FormalKBConfig`:

- Default path:

  ```bash
  FORMAL_KB_PATH=./data/formal/opencyc.owl  # default if not overridden
  ```

- Recommended for KBpedia:

  ```bash
  export FORMAL_KB_PATH="./data/formal/kbpedia_reference_concepts.n3"
  ```

This is resolved relative to the repo root when you run scripts from the
project directory.

### 2.3 Supported formats

`FormalReasoner` auto-detects the RDF serialization based on file
extension:

- `.ttl`, `.turtle` → `turtle`
- `.nt` → `nt`
- `.n3` → `n3`
- `.owl`, `.rdf`, `.xml` → `xml` (RDF/XML / OWL XML)

If no format can be guessed, it lets rdflib auto-detect.

---

## 3. `FormalReasoner` API (Python)

The core implementation is in `formal_reasoner.py`. High-level
behaviour:

- On init:
  - If `FORMAL_KB_PATH` (via `FormalKBConfig.path`) **exists**:
    - `rdflib.Graph.parse()` loads the ontology into memory.
  - Otherwise:
    - A tiny demo ontology is built into the same `Graph`.
- All reasoning is **lightweight RDFS subclass reasoning** over
  `rdfs:subClassOf` triples.

### 3.1 Basic usage

```python
from formal_reasoner import FormalReasoner, FormalReasonerError

# Ensure FORMAL_KB_PATH is set, or rely on default/demo
# export FORMAL_KB_PATH="./data/formal/kbpedia_reference_concepts.n3"

try:
    fr = FormalReasoner()
except FormalReasonerError as exc:
    raise SystemExit(f"Failed to initialize FormalReasoner: {exc}")

print("Human is_a Animal?", fr.is_a("Human", "Animal"))
print("Ancestors of Human:", fr.ancestors("Human"))
print("Descendants of Animal:", fr.descendants("Animal"))
print("Entails(Human, is_a, Animal)?", fr.entails("Human", "is_a", "Animal"))
```

### 3.2 Semantics

- **`is_a(entity, cls) -> bool`**
  - Treats both `entity` and `cls` as **class identifiers**, not
    instances.
  - Resolves them to URIs via a local-name index (e.g. `"Person"`
    → any URI ending `#Person` or `/Person`).
  - Returns `True` if `entity` == `cls` or there is an RDFS
    `subClassOf` chain from `entity` up to `cls`.

- **`ancestors(cls) -> list[str]`**
  - Returns the local names of all superclasses reachable via
    `rdfs:subClassOf` (excluding `cls` itself), deduplicated in
    traversal order.

- **`descendants(cls) -> list[str]`**
  - Returns the local names of all subclasses reachable via
    `rdfs:subClassOf` (excluding `cls` itself), deduplicated.

- **`entails(subject, predicate, obj) -> bool`**
  - Currently only understands type-like predicates:
    - `"is_a"`, `"rdf:type"` → delegates to `is_a(subject, obj)`.
  - Designed to be extensible later for property hierarchies or more
    complex entailments.

---

## 4. Demo Scripts

### 4.1 `demos/formal_demo.py` (direct API demo)

This demo script exercises `FormalReasoner` directly:

- Instantiates `FormalReasoner()`
- Prints results for:
  - `is_a("Human", "Animal")`
  - `ancestors("Human")`
  - `descendants("Animal")`
  - `entails("Human", "is_a", "Animal")`

Run it from the repo root:

```bash
. .venv/bin/activate
export FORMAL_KB_PATH="./data/formal/kbpedia_reference_concepts.n3"  # or any supported RDF/OWL
python demos/formal_demo.py
```

If `FORMAL_KB_PATH` is not set or the file is missing, it runs against
the built-in demo ontology but still exercises the same code paths.

### 4.2 `demos/formal_agent_demo.py` (persona-based demo)

This is the **agentic** demo: it routes queries through
`FormalReasoningPersona` instead of calling the reasoner directly.

Run it from the repo root:

```bash
. .venv/bin/activate
export FORMAL_KB_PATH="./data/formal/kbpedia_reference_concepts.n3"  # recommended
python -m demos.formal_agent_demo
```

It will:

- Call `bootstrap_default_personas()` to register personas (including
  `formal_reasoner`).
- Send four `formal_query` messages:
  - `is_a("Human", "Animal")`
  - `ancestors("Human")`
  - `descendants("Animal")`
  - `entails("Human", "is_a", "Animal")`
- Print the `formal_result` payloads returned by the persona.

This is the recommended starting point for other agents that want to use
formal reasoning via message passing.

---

## 5. Agent Integration: `FormalReasoningPersona`

The primary agent integration lives in `agent_persona.py` as
`FormalReasoningPersona`, which extends the existing
`spectate/mutate/dictate` pattern used by your R&D personas.

### 5.1 Persona lifecycle

- **Construction**:
  - Tries to instantiate a shared `FormalReasoner()`.
  - On failure, stores an initialization error string and keeps running
    so callers get structured error responses.

- **`mutate(events)`**:
  - Filters for messages with `kind == "formal_query"`.
  - Appends each payload + origin into an internal `_pending_requests`
    list.
  - *No external side-effects* here, following the persona convention.

- **`dictate()`**:
  - For each pending request, calls a small dispatcher that invokes the
    appropriate `FormalReasoner` method.
  - Emits one `AgentMessage` per request with `kind="formal_result"`.

### 5.2 Message contracts

**Incoming** (`kind = "formal_query"`):

```json
{
  "kind": "formal_query",
  "payload": {
    "op": "is_a" | "ancestors" | "descendants" | "entails",

    "entity": "Human",   // for op == "is_a"
    "class": "Animal",   // for op == "is_a", "ancestors", "descendants"

    "subject": "Human",   // for op == "entails"
    "predicate": "is_a",  // for op == "entails"
    "object": "Animal"    // for op == "entails"
  },
  "source": "some_caller",
  "target": "formal_reasoner"
}
```

**Outgoing** (`kind = "formal_result"`):

```json
{
  "kind": "formal_result",
  "payload": {
    "success": true,
    "op": "is_a",
    "query": { "op": "is_a", "entity": "Human", "class": "Animal" },
    "result": true
  },
  "source": "formal_reasoner",
  "target": "some_caller"
}
```

On errors (bad `op`, missing fields, initialization failure),
`success` is `false` and an `error` string is included:

```json
{
  "success": false,
  "op": "is_a",
  "query": { ... },
  "result": null,
  "error": "is_a requires 'entity' and 'class' fields"
}
```

### 5.3 Bootstrapping the persona

`bootstrap_default_personas()` in `agent_persona.py` now registers the
formal reasoning persona alongside the others:

- `"capability_rnd"`
- `"overseer"`
- `"web_search"`
- `"browser"`
- `"arxiv_browser"`
- `"web_research"`
- `"memory_demo"`
- `"formal_reasoner"`  ⟵ **new**
- `"echo"`

Typical call pattern from any Python code:

```python
from agent_persona import AgentMessage, bootstrap_default_personas, get_persona

bootstrap_default_personas()
formal = get_persona("formal_reasoner")

msg = AgentMessage(
    kind="formal_query",
    payload={"op": "ancestors", "class": "Person"},
    source="my_agent",
    target="formal_reasoner",
)

outgoing = formal.tick(msg)
response = outgoing[0].payload if outgoing else {"success": False}
```

### 5.4 How other personas can use it

- The **overseer** or **web_research** personas can delegate certain
  taxonomy / type questions to `formal_reasoner` by emitting
  `formal_query` messages.
- The **memory_demo** persona could be extended to use
  `FormalReasoner.is_a` to filter which facts are worth storing or to
  cluster memories by KBpedia types.

---

## 6. JSON-Schema Tool / Capability Pattern (Optional)

Your broader system already uses a JSON-schema-based capability
framework (`schemas/capabilities/*.json` + `executor.py`). The formal
reasoner can be exposed as a capability so LLMs in strict JSON-schema
mode can call it like any other tool.

### 6.1 Suggested capability shape

- **Capability ID** (example): `formal-reasoning-query-python`
- **Input schema** (conceptual):

  ```json
  {
    "type": "object",
    "additionalProperties": false,
    "properties": {
      "op": {
        "type": "string",
        "enum": ["is_a", "ancestors", "descendants", "entails"]
      },
      "entity": { "type": "string" },
      "class": { "type": "string" },
      "subject": { "type": "string" },
      "predicate": { "type": "string" },
      "object": { "type": "string" }
    },
    "required": ["op"]
  }
  ```

- **Output schema** (conceptual):

  ```json
  {
    "type": "object",
    "additionalProperties": false,
    "properties": {
      "success": { "type": "boolean" },
      "op": { "type": "string" },
      "query": { "type": "object" },
      "result": {},
      "error": { "type": "string" }
    },
    "required": ["success", "op", "query"]
  }
  ```

- **Effect schema**: trivial summary (e.g., `kind: "formal_reasoning"`
  with `success`, `op`, and maybe `latency_ms`).

Once a spec JSON is added under `schemas/capabilities/` and referenced
in `schemas/capabilities/index.json`, you can:

- Implement a small Python function in `executor.py` that:
  - Instantiates or reuses a global `FormalReasoner`.
  - Applies the same logic as `FormalReasoningPersona._handle_single`.
  - Returns the `{success, op, query, result, error?}` shape.
- Register that function in `_PYTHON_CAP_IMPLS` under the capability ID.

This makes the formal reasoner available as a first-class tool for any
LLM using your strict JSON-schema tool-calling layer.

---

## 7. Recommended Usage Patterns for Agents

- **When to use formal reasoning**:
  - Taxonomy questions ("Is X a kind of Y?").
  - Ontology navigation ("What kinds of Organization are there?").
  - Constraint checking ("Can a Person also be a Place?" → no).

- **Call order strategy** (for hybrid agents):
  - For **long unstructured documents**: vector store first.
  - For **entity relationships / facts**: Memgraph KG first.
  - For **types / ontological structure**: `FormalReasoner` first.

- **Example agent loop** (informal):
  - Parse user question.
  - If it looks like a type question → emit `formal_query` to
    `formal_reasoner`.
  - Else if it looks like a factual question → query KG or vector
    memory.
  - Combine results into final natural-language answer.

This guide should be enough for any new agent to:

- Load and query KBpedia (or another RDF/OWL ontology) via
  `FormalReasoner`.
- Use the `FormalReasoningPersona` to access formal reasoning through
  the existing message-based agent framework.
- (Optionally) wrap the same API as a JSON-schema capability for
  LLM-based tool use.
