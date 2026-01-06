"""Simple per-agent vector memory store (Phase 13.2 demo).

This module intentionally keeps the implementation lightweight and dependency-free:
- Embeddings are generated via a deterministic hashing trick over tokens.
- Vectors are stored in JSONL files under runs/memory/{persona_id}.jsonl.
- Similarity is plain cosine similarity over fixed-size float vectors.

The goal is to prove the plumbing and the spectate/mutate/dictate integration,
not to provide production-grade embeddings. A real system can swap out the
`embed_text` function and storage layer while preserving this interface.
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


ROOT = Path(__file__).resolve().parent


def embed_text(text: str, dim: int = 128) -> List[float]:
    """Very simple hash-based embedding over whitespace tokens.

    This is *not* semantically rich, but it is deterministic and cheap, and
    good enough to validate vector-store plumbing.
    """

    vec = [0.0] * dim
    for token in text.lower().split():
        h = hash(token)
        idx = h % dim
        vec[idx] += 1.0
    # L2-normalize to make cosine similarity meaningful.
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass
class MemoryItem:
    id: str
    ts: str
    text: str
    metadata: Dict[str, Any]
    embedding: List[float]


class VectorMemoryStore:
    """Very small JSONL-backed vector memory for a single persona.

    - Writes are append-only.
    - Reads scan the file linearly (fine for demo-scale data).
    """

    def __init__(self, persona_id: str, dim: int = 128) -> None:
        self.persona_id = persona_id
        self.dim = dim
        self.path = ROOT / "runs" / "memory" / f"{persona_id}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        item_id = str(uuid.uuid4())
        embedding = embed_text(text, self.dim)
        record: Dict[str, Any] = {
            "id": item_id,
            "ts": datetime.now(timezone.utc).isoformat(),
            "text": text,
            "metadata": metadata or {},
            "embedding": embedding,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        return item_id

    def _iter_items(self) -> List[MemoryItem]:
        if not self.path.is_file():
            return []
        items: List[MemoryItem] = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError:
                    continue
                items.append(
                    MemoryItem(
                        id=str(raw.get("id")),
                        ts=str(raw.get("ts")),
                        text=str(raw.get("text", "")),
                        metadata=dict(raw.get("metadata", {}) or {}),
                        embedding=list(raw.get("embedding", [])),
                    )
                )
        return items

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Return top_k most similar memories for the given query text."""

        if top_k <= 0:
            return []
        q_vec = embed_text(query, self.dim)
        items = self._iter_items()
        scored: List[Dict[str, Any]] = []
        for item in items:
            if len(item.embedding) != self.dim:
                continue
            score = _cosine(q_vec, item.embedding)
            scored.append(
                {
                    "id": item.id,
                    "ts": item.ts,
                    "text": item.text,
                    "metadata": item.metadata,
                    "score": score,
                }
            )
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]
