"""SchemaonNetwork – mycelium-style graph of Schemaons.

Implements the `SchemaonNetwork` abstraction described in the Schemaon
pivot docs (`schemaon-info.md` / `schemaons-pivot.md`):

- Holds a set of `Schemaon` nodes and directed edges between them.
- Enforces structural schema compatibility on edges
  (output_schema of `from` must satisfy input_schema of `to`).
- Provides `run_tick` to propagate data through the network.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from jsonschema import validate as jsonschema_validate

from .schemaon import Schemaon


class IncompatibleSchemaError(ValueError):
    """Raised when attempting to connect Schemaons with incompatible schemas."""


def _schema_compatible(output_schema: Dict[str, Any], input_schema: Dict[str, Any]) -> bool:
    """Best-effort structural compatibility check.

    For now we implement a conservative rule:
    - Both schemas must be type: "object".
    - All required properties of the input_schema must be present in
      output_schema.properties.
    - Where both define a `type` for a property, the types must match.
    This is intentionally simple and can be refined later.
    """

    if output_schema.get("type") != "object" or input_schema.get("type") != "object":
        return False

    in_props = input_schema.get("properties") or {}
    out_props = output_schema.get("properties") or {}
    in_required = input_schema.get("required") or []

    for name in in_required:
        if name not in out_props:
            return False

    for name, in_def in in_props.items():
        if name not in out_props:
            # Non-required props may be absent in output; that's acceptable.
            continue
        out_def = out_props[name]
        in_type = in_def.get("type")
        out_type = out_def.get("type")
        if in_type is not None and out_type is not None and in_type != out_type:
            return False

    return True


@dataclass
class SchemaonNetwork:
    """A network of Schemaons that grow via replication + mutation."""

    schemaons: Dict[str, Schemaon]
    edges: List[Tuple[str, str]]  # (from_id, to_id)

    def __init__(self) -> None:
        self.schemaons = {}
        self.edges = []

    def add_schemaon(self, schemaon: Schemaon) -> None:
        """Register a Schemaon node in the network."""

        self.schemaons[schemaon.id] = schemaon

    def spawn_variant(self, parent_id: str, mutation: Dict[str, Any]) -> Schemaon:
        """Create a variant of a Schemaon with mutated fields.

        Mutation options (keys in `mutation` dict):
        - "system_prompt": new system prompt string.
        - "input_schema": mutated input schema dict.
        - "output_schema": mutated output schema dict.
        Any fields not provided are inherited from the parent.
        """

        from uuid import uuid4

        if parent_id not in self.schemaons:
            raise KeyError(f"Unknown parent Schemaon id: {parent_id!r}")

        parent = self.schemaons[parent_id]
        variant = Schemaon(
            id=uuid4().hex[:8],
            input_schema=mutation.get("input_schema", parent.input_schema),
            system_prompt=mutation.get("system_prompt", parent.system_prompt),
            output_schema=mutation.get("output_schema", parent.output_schema),
        )
        return variant

    def connect(self, from_id: str, to_id: str) -> None:
        """Create an edge: output of `from_id` feeds into input of `to_id`."""

        if from_id not in self.schemaons or to_id not in self.schemaons:
            raise KeyError(f"Unknown schemaon id in edge: {from_id!r} -> {to_id!r}")

        from_schema = self.schemaons[from_id].output_schema
        to_schema = self.schemaons[to_id].input_schema

        if not _schema_compatible(from_schema, to_schema):
            raise IncompatibleSchemaError(f"Incompatible schemas for edge {from_id!r} -> {to_id!r}")

        self.edges.append((from_id, to_id))

    def run_tick(self, input_data: Dict[str, Any], source_id: str) -> List[Dict[str, Any]]:
        """Propagate data through the network starting from `source_id`.

        Returns a trace: list of dicts with keys:
            - node: Schemaon id
            - result: output object OR
            - error: validation or processing error string
        """

        if source_id not in self.schemaons:
            raise KeyError(f"Unknown source Schemaon id: {source_id!r}")

        current = input_data
        trace: List[Dict[str, Any]] = []

        visited: set[str] = set()
        queue: List[str] = [source_id]

        while queue:
            node_id = queue.pop(0)
            if node_id in visited:
                continue
            visited.add(node_id)

            schemaon = self.schemaons[node_id]
            try:
                # Validate against this node's input schema to catch mismatches early.
                jsonschema_validate(instance=current, schema=schemaon.input_schema)
                result = schemaon.process(current)
                trace.append({"node": node_id, "result": result})
                # Propagate result forward along outgoing edges.
                children = [to for (from_, to) in self.edges if from_ == node_id]
                queue.extend(children)
                current = result
            except Exception as exc:  # ValidationError, LLMBackendError, etc.
                trace.append({"node": node_id, "error": str(exc)})
                break

        return trace


__all__ = ["SchemaonNetwork", "IncompatibleSchemaError"]

