"""Vector store abstraction for global + per-agent memory (Phase 2).

Initial backend: Chroma with a lightweight, deterministic hash-based embedder
(re-using the `embed_text` logic from `vector_memory.py`).

The goal is to:
- Provide a clean API for agents to use vector search.
- Keep dependencies minimal and CPU-only friendly.
- Allow swapping backend/embedding later without touching agent code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from vector_memory import embed_text
import uuid

try:  # Optional dependency; error clearly if missing when used.
    import chromadb
except ImportError:  # pragma: no cover - depends on env
    chromadb = None  # type: ignore[assignment]


DEFAULT_DIM = 128


@dataclass
class VectorStoreConfig:
    backend: str = os.getenv("VECTOR_BACKEND", "chroma")
    global_path: Path = Path(os.getenv("VECTOR_GLOBAL_PATH", "./data/vector/global"))
    per_agent_base: Path = Path(os.getenv("VECTOR_PER_AGENT_PATH", "./data/vector/agents"))
    global_collection: str = os.getenv("VECTOR_GLOBAL_COLLECTION", "global_docs")
    agent_prefix: str = os.getenv("VECTOR_AGENT_PREFIX", "agent_")


class VectorStoreError(RuntimeError):
    pass


class ChromaVectorStore:
    """Thin wrapper around a Chroma collection.

    Uses `embed_text` (hash-based) for embeddings so we don't require
    heavyweight model downloads at this stage.
    """

    def __init__(self, collection: "chromadb.api.models.Collection.Collection", dim: int = DEFAULT_DIM):  # type: ignore[name-defined]
        if chromadb is None:  # pragma: no cover - env-specific
            raise VectorStoreError(
                "chromadb is not installed. Install it with `pip install chromadb` "
                "or pin it in requirements.txt."
            )
        self._collection = collection
        self._dim = dim

    def add_texts(
        self,
        texts: List[str],
        metadatas: Optional[List[Dict[str, Any]]] = None,
        ids: Optional[List[str]] = None,
    ) -> List[str]:
        if not texts:
            return []

        metadatas = metadatas or [{} for _ in texts]
        if len(metadatas) != len(texts):
            raise VectorStoreError("metadatas length must match texts length")

        if ids is None:
            # Generate UUIDs for each document.
            ids = [str(uuid.uuid4()) for _ in texts]
        else:
            if len(ids) != len(texts):
                raise VectorStoreError("ids length must match texts length")

        embeddings = [embed_text(t, dim=self._dim) for t in texts]

        self._collection.add(
            documents=texts,
            metadatas=metadatas,
            ids=ids,  # type: ignore[arg-type]
            embeddings=embeddings,
        )

        # Chroma returns no IDs directly; rely on passed-in ones if any.
        # For auto-generated IDs the caller would typically not care.
        return [i for i in ids if i is not None]

    def similarity_search(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        if k <= 0:
            return []
        q_emb = embed_text(query, dim=self._dim)
        res = self._collection.query(
            query_embeddings=[q_emb],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )

        out: List[Dict[str, Any]] = []
        # Chroma returns batched results; we only have one query.
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]

        for doc, meta, dist in zip(docs, metas, dists):
            out.append(
                {
                    "text": doc,
                    "metadata": meta or {},
                    # Distances are usually (1 - similarity) for cosine; invert for score.
                    "score": 1.0 - float(dist) if dist is not None else None,
                }
            )
        return out


def _ensure_chroma_client(path: Path) -> "chromadb.Client":  # type: ignore[name-defined]
    if chromadb is None:
        raise VectorStoreError(
            "chromadb is not installed. Install it with `pip install chromadb` "
            "or pin it in requirements.txt."
        )
    path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(path))
    return client


def get_global_store(config: Optional[VectorStoreConfig] = None) -> ChromaVectorStore:
    """Return a vector store for global documents.

    Uses Chroma persistent collections stored under `config.global_path`.
    """

    cfg = config or VectorStoreConfig()
    if cfg.backend != "chroma":
        raise VectorStoreError(f"Unsupported backend: {cfg.backend!r} (only 'chroma' supported for now)")

    client = _ensure_chroma_client(cfg.global_path)
    coll = client.get_or_create_collection(
        name=cfg.global_collection,
        metadata={"hnsw:space": "cosine"},
    )
    return ChromaVectorStore(coll)


def get_agent_store(agent_id: str, config: Optional[VectorStoreConfig] = None) -> ChromaVectorStore:
    """Return a per-agent vector store.

    Each agent gets its own Chroma collection under a shared persistent directory.
    """

    cfg = config or VectorStoreConfig()
    if cfg.backend != "chroma":
        raise VectorStoreError(f"Unsupported backend: {cfg.backend!r} (only 'chroma' supported for now)")

    base = cfg.per_agent_base
    client = _ensure_chroma_client(base)
    name = f"{cfg.agent_prefix}{agent_id}"
    coll = client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )
    return ChromaVectorStore(coll)


__all__ = [
    "VectorStoreConfig",
    "VectorStoreError",
    "ChromaVectorStore",
    "get_global_store",
    "get_agent_store",
]
