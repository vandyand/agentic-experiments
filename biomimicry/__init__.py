"""Biomimetic brain package.

This package implements a synthetic brain inspired by:

- Cortical columns / Thousand Brains Theory (Reason Units / ``CorticalColumn``).
- Global Workspace Theory (winner-take-all broadcasting via ``GlobalWorkspace``).
- Hippocampal episodic memory (``Hippocampus`` wrapping vector memory).
- Active Inference & self-rewarding LMs (LLM-as-judge + tournaments).

Phase 0 only provides **lightweight scaffolding**:

- Class stubs for the main components.
- A small OpenRouter JSON-schema helper in ``llm_backend.py``.
- Package-level constants for log locations under ``runs/biomimicry/``.

Later phases will:

- Flesh out the CorticalColumn / GlobalWorkspace / Hippocampus / Evolution logic.
- Wire in strict JSON Schema validation and LLM-as-judge scoring.
- Add demos and evaluation harnesses.
"""

from __future__ import annotations

from pathlib import Path


# Root of the repository (this file lives in /biomimicry/__init__.py).
ROOT = Path(__file__).resolve().parent.parent

# Canonical log file locations for biomimicry components.
BIOMIMICRY_RUNS_DIR = ROOT / "runs" / "biomimicry"

COLUMNS_LOG_PATH = BIOMIMICRY_RUNS_DIR / "columns.jsonl"
WORKSPACE_LOG_PATH = BIOMIMICRY_RUNS_DIR / "workspace.jsonl"
EVOLUTION_LOG_PATH = BIOMIMICRY_RUNS_DIR / "evolution.jsonl"
JUDGMENTS_LOG_PATH = BIOMIMICRY_RUNS_DIR / "judgments.jsonl"


def ensure_runs_dir() -> None:
    """Ensure the biomimicry runs directory exists.

    This is a tiny helper so downstream code can call it before appending to one
    of the JSONL log files defined above.
    """

    BIOMIMICRY_RUNS_DIR.mkdir(parents=True, exist_ok=True)


__all__ = [
    "BIOMIMICRY_RUNS_DIR",
    "COLUMNS_LOG_PATH",
    "WORKSPACE_LOG_PATH",
    "EVOLUTION_LOG_PATH",
    "JUDGMENTS_LOG_PATH",
    "ensure_runs_dir",
]

