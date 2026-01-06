"""Small CLI demo for the knowledge graph client.

This demo:
- connects to the local Memgraph instance
- optionally relies on `scripts/seed_test_kg.py` having been run
- prints example queries (entity lookup, neighbors, paths, relationships)
"""

from __future__ import annotations

from pprint import pprint
from pathlib import Path
import sys

# Ensure repo root is on sys.path when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge_graph import KnowledgeGraphClient


def main() -> None:
    kg = KnowledgeGraphClient()

    print("=== Entity: python ===")
    python = kg.get_entity("python")
    pprint(python)

    print("\n=== Neighbors of python (depth=2) ===")
    neighbors = kg.get_neighbors("python", max_depth=2)
    pprint(neighbors)

    print("\n=== Relationships connected to python ===")
    rels = kg.query_relationships("python", direction="both")
    pprint(rels)

    print("\n=== Paths from python to machine_learning (depth<=3) ===")
    paths = kg.find_paths("python", "machine_learning", max_depth=3)
    pprint(paths)

    kg.close()


if __name__ == "__main__":
    main()
