"""Demo for the vector store abstraction (Phase 2).

- Creates / connects to a global vector store and inserts a few documents.
- Creates a per-agent store and inserts a few "memories".
- Runs similarity search on both and prints the results.

Requires:
- `chromadb` installed (see requirements.txt)
"""

from __future__ import annotations

from pathlib import Path
from pprint import pprint
import sys

# Ensure repo root is on sys.path when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vector_store import VectorStoreConfig, get_global_store, get_agent_store  # noqa: E402


def demo_global() -> None:
    print("=== Global vector store demo ===")
    cfg = VectorStoreConfig()
    store = get_global_store(cfg)

    texts = [
        "Memgraph is a high-performance in-memory graph database.",
        "SearxNG is a privacy-respecting metasearch engine.",
        "Python is a popular general-purpose programming language.",
        "Vector databases store embeddings for similarity search.",
    ]
    metas = [
        {"topic": "graph_db"},
        {"topic": "search"},
        {"topic": "language"},
        {"topic": "vector_db"},
    ]

    store.add_texts(texts, metadatas=metas)

    query = "graph database for knowledge graphs"
    print(f"Query: {query!r}\n")
    results = store.similarity_search(query, k=3)
    pprint(results)


def demo_agent(agent_id: str = "demo_agent") -> None:
    print("\n=== Per-agent vector store demo ===")
    cfg = VectorStoreConfig()
    store = get_agent_store(agent_id, cfg)

    memories = [
        "User prefers concise responses and local tools.",
        "Agent successfully configured Memgraph and SearxNG.",
        "User is interested in neuro-symbolic AI and knowledge graphs.",
    ]
    metas = [
        {"kind": "preference"},
        {"kind": "achievement"},
        {"kind": "interest"},
    ]

    store.add_texts(memories, metadatas=metas)

    query = "What does the user care about?"
    print(f"Query: {query!r}\n")
    results = store.similarity_search(query, k=3)
    pprint(results)


def main() -> None:
    demo_global()
    demo_agent()


if __name__ == "__main__":
    main()
