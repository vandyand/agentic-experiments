## Formal KB Setup (OpenCyc / KBpedia OWL)

**Goal**: Use a real OWL ontology (OpenCyc or KBpedia slice) with `FormalReasoner` so agents can perform type/ontology-aware reasoning instead of only using the built-in demo hierarchy.

This assumes:
- `FormalReasoner` from `formal_reasoner.py` is already in place.
- Config (`config/kb.yaml`) includes a `formal_kb.path` pointing to an OWL file.

---

## 1. Choosing an OWL Source

From the docs in `docs/multi-agent-kb+.md` and `docs/multi-agent-kb.md`, the main options for a formal ontology layer are:

- **OpenCyc** (ontology / formal reasoning):
  - Very small (~20 MB XML/OWL range in the referenced docs).
  - Focused on upper ontology and common-sense categories.
  - URL in the docs (may change over time):
    - `https://sw.cyc.com/cyc-api/OpenCyc-latest.xml.gz`
  - Advantage: fast to download and load, good for type hierarchies.

- **KBpedia** (aggregated ontology + mappings):
  - Combines multiple sources (Wikipedia, Wikidata, DBpedia, GeoNames, OpenCyc, schema.org).
  - Upper ontology + typologies; good for structured reasoning.
  - Size depends on distribution; typically on the order of **hundreds of MB** for the full OWL, which is fine for your 32 GB RAM / 1 TB disk.
  - Landing page: `https://kbpedia.org` (choose an appropriate OWL/TTL export).

**Recommendation** for first integration:

- Start with **OpenCyc** or a **KBpedia upper-ontology-only OWL** (smaller file) to validate the pipeline.
- You can move to a larger KBpedia OWL later if you need richer coverage.

---

## 2. File Layout & Config

We keep all formal KB files under:

- `data/formal/`

Examples:

- `data/formal/opencyc.owl`
- `data/formal/kbpedia.owl`

Update `config/kb.yaml` (copy from `config/kb.example.yaml` if you haven’t already):

```yaml
formal_kb:
  # Path to OWL/RDF file(s) for OpenCyc / KBpedia slice
  path: "./data/formal/opencyc.owl"  # or ./data/formal/kbpedia.owl
  reasoner: "owlready2"
```

You can also override via environment variable:

```bash
export FORMAL_KB_PATH="./data/formal/kbpedia.owl"
```

---

## 3. Downloading a Real OWL File

### 3.1. OpenCyc (from docs)

From `docs/multi-agent-kb+.md`:

```bash
cd data/formal
wget https://sw.cyc.com/cyc-api/OpenCyc-latest.xml.gz
gunzip OpenCyc-latest.xml.gz

# Optionally rename to match config
mv OpenCyc-latest.xml opencyc.owl
```

Then ensure either:

- `formal_kb.path: "./data/formal/opencyc.owl"` in `config/kb.yaml`, or
- `export FORMAL_KB_PATH="./data/formal/opencyc.owl"` in your shell before running agents.

### 3.2. KBpedia (ontology slice)

KBpedia’s site (`https://kbpedia.org`) offers OWL/TTL distributions. The exact URLs and sizes can change over time, but the integration pattern is the same:

1. Download the OWL file you want (e.g., the main KBpedia ontology or a reduced upper-ontology subset) into `data/formal/`, for example:

   ```bash
   cd data/formal
   # Example placeholder; replace with the actual OWL download URL from kbpedia.org
   wget https://example.org/kbpedia-ontology.owl -O kbpedia.owl
   ```

2. Point the config/env at this file:

   ```bash
   export FORMAL_KB_PATH="./data/formal/kbpedia.owl"
   ```

3. Run the demo (see below) to validate it loads.

> Note: KBpedia OWL files can be **100–200+ MB** depending on the distribution; this is fine for your hardware but expect a bit of load time on first import.

---

## 4. How `FormalReasoner` Uses the OWL File

`FormalReasoner` (from `formal_reasoner.py`) behaves as follows:

- Reads `FORMAL_KB_PATH` (or `formal_kb.path` from `config/kb.yaml` if you wire that in a config loader later).
- If the file **exists**, it does:

  ```python
  onto = owlready2.get_ontology(path.resolve().as_uri()).load()
  self.onto = onto
  ```

- If the file **does not exist**, it logs a warning and builds a tiny demo ontology in memory:
  - `Animal` → `Mammal` → `Human`.

Once `self.onto` is set, the core APIs:

- `is_a(entity, cls)`
- `ancestors(cls)`
- `descendants(cls)`
- `entails(subject, predicate, obj)`

operate over the classes defined in the loaded OWL file.

---

## 5. Verifying with `formal_demo.py`

After you’ve placed a real OWL file and pointed `FORMAL_KB_PATH` or `formal_kb.path` at it, you can test with:

```bash
. .venv/bin/activate
export FORMAL_KB_PATH="./data/formal/opencyc.owl"  # or ./data/formal/kbpedia.owl
python demos/formal_demo.py
```

The current demo does:

- Prints `is_a('Human', 'Animal')` and related info.
- If those class names do not exist in your ontology, it will still run, but the answers may be `False`.

To inspect what classes are actually available in your OWL file, you can run:

```bash
python - << 'EOF'
from formal_reasoner import FormalReasoner

fr = FormalReasoner()
onto = fr.onto
print("Loaded ontology:", onto)

print("Sample classes (first 20):")
for cls in list(onto.classes())[:20]:
    print(" -", cls.name)
EOF
```

You can then plug those class names into `is_a`, `ancestors`, and `descendants`.

---

## 6. Next Enhancements (Optional)

For a future agent to extend this:

- Add a small helper script `scripts/inspect_formal_kb.py` that:
  - Lists top-level classes (those with no superclasses other than `Thing`).
  - Shows a few example ancestor/descendant chains.
- Optionally, add a lightweight **mapping layer** from ontology class names to more LLM-friendly labels (e.g., mapping `KBpedia_Animal` → `Animal`).
- If the KB is large (hundreds of MB), consider:
  - Preloading only the upper ontology.
  - Or using `owlready2` reasoner options sparingly to avoid long startup times.

This setup doc should give any coding agent all the context needed to plug in a real OpenCyc/KBpedia OWL file and make `FormalReasoner` operate over it instead of the demo ontology.
