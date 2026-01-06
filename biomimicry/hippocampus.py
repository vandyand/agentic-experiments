"""Hippocampus – episodic memory wrapper scaffold.

Phase 0:
    - Define the public `Hippocampus` interface.
    - Wire in the existing vector memory abstractions at the type level only.

In later phases this component will:

- Store per-episode traces (task, broadcast, action, outcome, scores, column_id).
- Use `vector_memory.VectorMemoryStore` or `vector_store.get_agent_store` for recall.
- Provide a simple `store(...)` / `recall(...)` API to `GlobalWorkspace`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from vector_memory import VectorMemoryStore


@dataclass
class HippocampusConfig:
    """Configuration for the Hippocampus layer."""

    persona_id: str = "biomimicry_brain"
    embedding_dim: int = 128


class Hippocampus:
    """Simple episodic memory module backed by `VectorMemoryStore`.

    Responsibilities in Phase 3:

    - Store per-episode traces (task, broadcast, winner output, scores, etc.).
    - Provide lightweight `store(...)` / `recall(...)` APIs for GlobalWorkspace.
    - Keep implementation dependency-light and demo-friendly; this is not meant
      to be a production-grade vector DB wrapper.
    """

    def __init__(self, config: Optional[HippocampusConfig] = None) -> None:
        self.config = config or HippocampusConfig()
        # Reuse the existing JSONL-backed, hash-embedding memory for now.
        self._store = VectorMemoryStore(self.config.persona_id, dim=self.config.embedding_dim)

    def store(self, episode: Dict[str, Any]) -> str:
        """Persist a single episodic memory.

        Parameters
        ----------
        episode:
            Arbitrary JSON-serializable dict representing one brain tick outcome.
            Later phases will align this with `brain_tick_trace.schema.json`.

        Returns
        -------
        str
            An opaque memory identifier (UUID) as returned by `VectorMemoryStore`.
        """

        text = episode.get("summary") or episode.get("text") or str(episode)
        return self._store.add(text=text, metadata=episode)

    def recall(self, query: Dict[str, Any], task_type: Optional[str] = None, k: int = 5) -> List[Dict[str, Any]]:
        """Retrieve the top-k most similar past episodes.

        Parameters
        ----------
        query:
            JSON-like object describing the current situation (task + context).
        task_type:
            Optional coarse label for filtering (not yet used; reserved for Phase 3).
        k:
            Maximum number of episodes to return.
        """

        text = query.get("summary") or query.get("text") or str(query)
        results = self._store.search(text, top_k=k)
        # Each result is a dict with keys: id, ts, text, metadata, score.
        return results


__all__ = ["HippocampusConfig", "Hippocampus"]

