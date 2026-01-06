"""Attributed graph primitives for pythonic planted tasks.

This module introduces a minimal representation for **attributed,
homogeneous graphs** that can be used by planted task generators and
future constraint interpreters.

The goals are:

- Keep the existing adjacency-matrix representation intact so current
  solvers continue to work.
- Attach a simple, per-graph `NodeSchema` plus `node_data` list that
  describe metadata for each node (e.g. weight, color, region).
- Provide a natural stepping stone toward richer, typed / heterogeneous
  graphs without forcing an immediate change everywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class NodeSchema:
    """Schema for per-node metadata in an attributed graph.

    The schema is intentionally lightweight: a human-readable `name`
    plus a mapping from field name to a simple type tag (e.g. "int",
    "float", "str"). The exact enforcement of types is left to callers
    and future validators.
    """

    name: str
    fields: Dict[str, str]  # field_name -> type tag


@dataclass
class AttributedGraph:
    """Homogeneous graph with per-node metadata.

    This augments the existing adjacency-matrix view with:
    - `node_data[i]`: a dictionary of metadata for node i following
      `node_schema.fields`.
    - `node_schema`: describes what keys/types we expect in `node_data`.

    For now this is a convenience container; planted tasks expose the
    underlying pieces (`adjacency`, `node_data`, `node_schema`) directly
    in their input dictionaries rather than this class itself.
    """

    adjacency: List[List[int]]
    node_data: List[Dict[str, Any]]
    node_schema: NodeSchema


__all__ = ["NodeSchema", "AttributedGraph"]

