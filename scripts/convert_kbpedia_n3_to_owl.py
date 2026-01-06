"""Convert KBpedia N3 files to RDF/XML (OWL) for owlready2.

This script is intended for local, one-time (or infrequent) conversion of the
KBpedia reference concepts files you downloaded under `data/formal/`:

- kbpedia_reference_concepts.n3
- (optionally) kbpedia_reference_concepts_linkage.n3
- (optionally) kbpedia_reference_concepts_linkage_inferrence_extended.n3

We convert the base file first to keep things small and simple. The output is
an RDF/XML file that owlready2 can load easily.
"""

from __future__ import annotations

from pathlib import Path

from rdflib import Graph


BASE_DIR = Path(__file__).resolve().parents[1]
FORMAL_DIR = BASE_DIR / "data" / "formal"


def convert_n3_to_owl(n3_path: Path, owl_path: Path) -> None:
    print(f"Loading N3 from {n3_path} ...")
    g = Graph()
    g.parse(str(n3_path), format="n3")
    print(f"Graph has {len(g):,} triples")

    owl_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Serializing to RDF/XML at {owl_path} ... (this may take a while)")
    g.serialize(destination=str(owl_path), format="xml")
    print("Done.")


def main() -> None:
    n3_path = FORMAL_DIR / "kbpedia_reference_concepts.n3"
    owl_path = FORMAL_DIR / "kbpedia_reference_concepts.owl"

    if not n3_path.is_file():
        print(f"N3 file not found: {n3_path}")
        return

    convert_n3_to_owl(n3_path, owl_path)
    print("\nYou can now point FORMAL_KB_PATH or formal_kb.path at:")
    print(f"  {owl_path}")


if __name__ == "__main__":
    main()
