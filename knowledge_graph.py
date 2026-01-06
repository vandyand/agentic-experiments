"""Shared symbolic knowledge graph client (Phase 13.1).

This module provides a thin, Memgraph/Neo4j-compatible Cypher interface that
the rest of the system can treat as the global knowledge substrate.

Design goals for now:
- Simple, readable API for adding/querying entities and relationships.
- Default to a local Memgraph instance at bolt://localhost:7687.
- Fail fast with clear errors if the KG service is not running.

Larger-scale concerns (e.g. importing a Wikidata subset) are left to later
sub-phases; this file focuses on plumbing and agent integration.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from neo4j import GraphDatabase


logger = logging.getLogger(__name__)


class KnowledgeGraphClient:
    """Agent-friendly client for a Memgraph/Neo4j knowledge graph."""

    def __init__(
        self,
        host: str = "localhost",
        port: int = 7687,
        username: str = "",
        password: str = "",
    ) -> None:
        self.uri = f"bolt://{host}:{port}"
        auth = (username, password) if username else None
        self.driver = GraphDatabase.driver(self.uri, auth=auth, encrypted=False)
        self._verify_connection()

    def _verify_connection(self) -> None:
        try:
            with self.driver.session() as session:
                _ = session.run("RETURN 1 as status").single()
            logger.info("Connected to knowledge graph at %s", self.uri)
        except Exception as exc:  # pragma: no cover - env-specific
            logger.error("Failed to connect to knowledge graph at %s: %s", self.uri, exc)
            raise

    def close(self) -> None:
        self.driver.close()

    # --- Write operations -------------------------------------------------

    def add_entity(self, entity_id: str, label: str, properties: Optional[Dict[str, Any]] = None) -> None:
        """Create or update a node with a given label and id."""

        props = properties or {}
        cypher = f"""
        MERGE (n:{label} {{id: $entity_id}})
        SET n += $props
        """
        with self.driver.session() as session:
            session.run(cypher, entity_id=entity_id, props=props).consume()

    def add_relationship(
        self,
        source_id: str,
        target_id: str,
        rel_type: str,
        properties: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Create or update a relationship between two entities."""

        props = properties or {}
        cypher = f"""
        MATCH (a {{id: $source_id}})
        MATCH (b {{id: $target_id}})
        MERGE (a)-[r:{rel_type}]->(b)
        SET r += $props
        """
        with self.driver.session() as session:
            session.run(
                cypher,
                source_id=source_id,
                target_id=target_id,
                props=props,
            ).consume()

    # --- Read operations --------------------------------------------------

    def get_entity(self, entity_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single entity by its id, or None if missing."""

        cypher = "MATCH (n {id: $entity_id}) RETURN labels(n) as labels, properties(n) as props"
        with self.driver.session() as session:
            rec = session.run(cypher, entity_id=entity_id).single()
        if rec is None:
            return None
        result: Dict[str, Any] = {"id": entity_id, "labels": rec["labels"]}
        result.update(rec["props"])
        return result

    def get_neighbors(self, entity_id: str, max_depth: int = 1) -> List[Dict[str, Any]]:
        """Return neighbors of an entity up to a given relationship depth."""

        cypher = f"""
        MATCH (n {{id: $entity_id}})-[r*1..{max_depth}]-(m)
        RETURN DISTINCT m as node
        """
        with self.driver.session() as session:
            result = session.run(cypher, entity_id=entity_id)
            out: List[Dict[str, Any]] = []
            for rec in result:
                node = rec["node"]
                data = {"id": node.get("id"), **dict(node)}
                out.append(data)
        return out

    def query_relationships(
        self,
        entity_id: str,
        direction: str = "both",
    ) -> List[Dict[str, Any]]:
        """Return relationships connected to an entity.

        Args:
            entity_id: The id of the central entity.
            direction: One of \"outgoing\", \"incoming\", or \"both\".

        Returns:
            List of dicts with keys: rel_type, source, target, properties.
        """

        if direction == "outgoing":
            cypher = """
            MATCH (n {id: $entity_id})-[r]->(m)
            RETURN type(r) AS rel_type, n AS source, m AS target, properties(r) AS props
            """
        elif direction == "incoming":
            cypher = """
            MATCH (m)-[r]->(n {id: $entity_id})
            RETURN type(r) AS rel_type, m AS source, n AS target, properties(r) AS props
            """
        else:  # both
            cypher = """
            MATCH (a)-[r]-(b)
            WHERE a.id = $entity_id OR b.id = $entity_id
            RETURN type(r) AS rel_type, a AS source, b AS target, properties(r) AS props
            """

        with self.driver.session() as session:
            result = session.run(cypher, entity_id=entity_id)
            out: List[Dict[str, Any]] = []
            for rec in result:
                out.append(
                    {
                        "rel_type": rec["rel_type"],
                        "source": dict(rec["source"]),
                        "target": dict(rec["target"]),
                        "properties": dict(rec["props"]),
                    }
                )
        return out

    def find_paths(self, source_id: str, target_id: str, max_depth: int = 3) -> List[List[Dict[str, Any]]]:
        """Find simple paths between two entities."""

        cypher = f"""
        MATCH p = (a {{id: $source_id}})-[*1..{max_depth}]-(b {{id: $target_id}})
        WITH nodes(p) AS ns
        UNWIND ns AS n
        WITH ns, collect({{id: n.id, labels: labels(n)}}) AS path
        RETURN path
        """
        with self.driver.session() as session:
            result = session.run(cypher, source_id=source_id, target_id=target_id)
            return [rec["path"] for rec in result]


__all__ = ["KnowledgeGraphClient"]

