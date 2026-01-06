"""Small smoke test for the shared knowledge graph client.

Requires a Memgraph/Neo4j-compatible server to be running locally, e.g.:

  docker run -it -d \
    -p 7687:7687 \
    --name memgraph \
    memgraph/memgraph
"""

from knowledge_graph import KnowledgeGraphClient


def main() -> None:
    kg = KnowledgeGraphClient()

    # Add a tiny triangle of concepts.
    kg.add_entity("python", "Language", {"name": "Python", "year_created": 1991})
    kg.add_entity("data_science", "Field", {"name": "Data Science"})
    kg.add_entity("machine_learning", "Field", {"name": "Machine Learning"})

    kg.add_relationship("python", "data_science", "USED_IN", {"popularity": 0.95})
    kg.add_relationship("python", "machine_learning", "USED_IN", {"popularity": 0.9})
    kg.add_relationship("machine_learning", "data_science", "SUBFIELD_OF", {})

    entity = kg.get_entity("python")
    print("Entity python:", entity)

    neighbors = kg.get_neighbors("python", max_depth=2)
    print("Neighbors of python (<=2 hops):", neighbors)

    paths = kg.find_paths("python", "data_science", max_depth=3)
    print("Paths python -> data_science:", paths)

    kg.close()


if __name__ == "__main__":
    main()
