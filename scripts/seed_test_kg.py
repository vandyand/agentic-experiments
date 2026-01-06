"""Seed a small test knowledge graph in Memgraph.

This script is safe to run multiple times; it uses MERGE to avoid duplicates.

It expects a Memgraph-compatible instance on bolt://localhost:7687, or whatever
`KnowledgeGraphClient` is configured to use.
"""

from __future__ import annotations

from pathlib import Path
import sys

# Ensure repo root is on sys.path when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge_graph import KnowledgeGraphClient


def seed() -> None:
    kg = KnowledgeGraphClient()

    # Core entities
    kg.add_entity(
        "python",
        "Language",
        {
            "name": "Python",
            "year_created": 1991,
            "creator": "Guido van Rossum",
            "type": "general-purpose",
        },
    )

    kg.add_entity(
        "data_science",
        "Field",
        {
            "name": "Data Science",
            "description": "Extracting insights from data",
        },
    )

    kg.add_entity(
        "machine_learning",
        "Field",
        {
            "name": "Machine Learning",
            "description": "Building predictive models",
        },
    )

    kg.add_entity(
        "memgraph",
        "Database",
        {
            "name": "Memgraph",
            "kind": "graph",
        },
    )

    # Relationships
    kg.add_relationship(
        "python",
        "data_science",
        "PRIMARY_TOOL",
        {"adoption": 0.95},
    )

    kg.add_relationship(
        "python",
        "machine_learning",
        "PRIMARY_TOOL",
        {"adoption": 0.9},
    )

    kg.add_relationship(
        "data_science",
        "machine_learning",
        "CONTAINS",
        {"note": "ML is a subfield of data science"},
    )

    kg.add_relationship(
        "python",
        "memgraph",
        "HAS_DRIVER",
        {"protocol": "bolt"},
    )

    kg.close()


if __name__ == "__main__":
    seed()
    print("Seeded test knowledge graph into Memgraph.")
