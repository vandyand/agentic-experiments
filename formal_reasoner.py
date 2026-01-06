"""Formal reasoning layer over an OWL/RDF ontology (Phase 3).

This implementation uses `rdflib` to load an ontology (e.g., a KBpedia N3/TTL
file or an OpenCyc/OWL file) and provides simple, explicit reasoning helpers
over the class hierarchy:

- Load an ontology from a configured OWL/RDF/N3/Turtle file.
- Fall back to a tiny built-in demo ontology (Human → Mammal → Animal) if the
  configured file is missing.
- Provide simple APIs for agents:
  - `is_a(entity, class_)`
  - `ancestors(class_)`
  - `descendants(class_)`
  - `entails(subject, predicate, obj)` (currently a thin wrapper around
    `is_a` for type-like predicates).

We intentionally avoid heavy external description logic reasoners for now and
implement only lightweight subclass reasoning using RDFS.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set

from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, OWL


logger = logging.getLogger(__name__)


@dataclass
class FormalKBConfig:
    """Configuration for the formal knowledge base.

    Values are derived from environment variables or sensible defaults; a
    higher-level config loader can pass explicit values if desired.
    """

    path: Path = Path(os.getenv("FORMAL_KB_PATH", "./data/formal/opencyc.owl"))


class FormalReasonerError(RuntimeError):
    pass


class FormalReasoner:
    """Thin, agent-friendly interface to an OWL/RDF ontology via rdflib.

    If the configured KB file does not exist, a tiny in-memory demo ontology
    is built instead (Human ⊑ Mammal ⊑ Animal), so the API is always usable.
    """

    def __init__(self, config: Optional[FormalKBConfig] = None) -> None:
        self.config = config or FormalKBConfig()
        self.graph: Graph = Graph()
        self.class_index: Dict[str, Set[URIRef]] = {}

        if self.config.path.is_file():
            self._load_from_file(self.config.path)
        else:
            # Log at INFO so normal scripts do not emit noisy warnings when the
            # optional formal KB file is absent; the demo ontology is usually
            # sufficient for agent experiments.
            logger.info(
                "Formal KB file %s not found; using built-in demo ontology.",
                self.config.path,
            )
            self._build_demo_graph()

        self._build_class_index()

    # ------------------------------------------------------------------
    # Loading helpers
    # ------------------------------------------------------------------

    def _guess_format(self, path: Path) -> Optional[str]:
        """Guess RDF serialization format from file extension."""

        suf = path.suffix.lower()
        if suf in {".ttl", ".turtle"}:
            return "turtle"
        if suf == ".nt":
            return "nt"
        if suf == ".n3":
            return "n3"
        if suf in {".owl", ".rdf", ".xml"}:
            return "xml"
        return None

    def _load_from_file(self, path: Path) -> None:
        fmt = self._guess_format(path)
        logger.info("Loading formal KB from %s (format=%s)", path, fmt or "auto")
        try:
            if fmt:
                self.graph.parse(str(path), format=fmt)
            else:
                self.graph.parse(str(path))
        except Exception as e:  # pragma: no cover - environment / file specific
            raise FormalReasonerError(f"Failed to parse ontology {path}: {e}")

    def _build_demo_graph(self) -> None:
        """Create a tiny in-memory ontology for demonstration/testing.

        Classes:
        - demo:Animal
        - demo:Mammal  (rdfs:subClassOf demo:Animal)
        - demo:Human   (rdfs:subClassOf demo:Mammal)
        """

        demo = Namespace("http://example.org/demo#")
        g = self.graph
        g.bind("demo", demo)

        # Declare classes
        g.add((demo.Animal, RDF.type, OWL.Class))
        g.add((demo.Mammal, RDF.type, OWL.Class))
        g.add((demo.Human, RDF.type, OWL.Class))

        # Subclass relationships
        g.add((demo.Mammal, RDFS.subClassOf, demo.Animal))
        g.add((demo.Human, RDFS.subClassOf, demo.Mammal))

        logger.info("Loaded demo ontology: Human ⊑ Mammal ⊑ Animal")

    # ------------------------------------------------------------------
    # Indexing helpers
    # ------------------------------------------------------------------

    def _local_name(self, uri: URIRef) -> str:
        """Extract a human-readable local name from a URIRef."""

        s = str(uri)
        # Common patterns: ...#Name or .../Name
        if "#" in s:
            s = s.rsplit("#", 1)[1]
        elif "/" in s:
            s = s.rsplit("/", 1)[1]
        return s

    def _build_class_index(self) -> None:
        """Build a mapping from local class names to IRIs.

        Many ontologies (incl. KBpedia) use long IRIs with prefixes. For ease
        of use from agents, we index by the local fragment (e.g., `Animal` for
        `http://example.org/ontology/Animal`). If multiple IRIs share the same
        local name, we keep all of them in a set.
        """

        index: Dict[str, Set[URIRef]] = {}

        for c in self.graph.subjects(RDF.type, OWL.Class):
            name = self._local_name(c)
            if not name:
                continue
            index.setdefault(name, set()).add(c)

        # Some ontologies use rdfs:Class but not owl:Class; include those too.
        for c in self.graph.subjects(RDF.type, RDFS.Class):
            name = self._local_name(c)
            if not name:
                continue
            index.setdefault(name, set()).add(c)

        self.class_index = index
        logger.info("Indexed %d distinct class names from formal KB", len(index))

    def _resolve_class(self, name: str) -> Optional[URIRef]:
        """Resolve a local class name to a representative URIRef.

        If multiple IRIs share the same local name, we arbitrarily return one.
        """

        candidates = self.class_index.get(name)
        if not candidates:
            return None
        return next(iter(candidates))

    # ------------------------------------------------------------------
    # Internal graph traversals
    # ------------------------------------------------------------------

    def _ancestors_uris(self, cls_uri: URIRef) -> Set[URIRef]:
        """Return set of ancestor class URIs via `rdfs:subClassOf`."""

        visited: Set[URIRef] = set()
        stack: List[URIRef] = [cls_uri]
        while stack:
            current = stack.pop()
            for parent in self.graph.objects(current, RDFS.subClassOf):
                if isinstance(parent, URIRef) and parent not in visited:
                    visited.add(parent)
                    stack.append(parent)
        return visited

    def _descendants_uris(self, cls_uri: URIRef) -> Set[URIRef]:
        """Return set of descendant class URIs via `rdfs:subClassOf` (inverse)."""

        visited: Set[URIRef] = set()
        stack: List[URIRef] = [cls_uri]
        while stack:
            current = stack.pop()
            for child in self.graph.subjects(RDFS.subClassOf, current):
                if isinstance(child, URIRef) and child not in visited:
                    visited.add(child)
                    stack.append(child)
        return visited

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def is_a(self, entity: str, cls: str) -> bool:
        """Return True if `entity` is (transitively) a subclass of `cls`.

        For now we consider both `entity` and `cls` as *class* identifiers and
        perform RDFS `rdfs:subClassOf` reasoning:

        - If `entity == cls`, returns True.
        - Else, returns True if there is a chain of `rdfs:subClassOf` from
          `entity` up to `cls`.
        """

        entity_uri = self._resolve_class(entity)
        target_uri = self._resolve_class(cls)
        if not entity_uri or not target_uri:
            return False
        if entity_uri == target_uri:
            return True

        for ancestor in self._ancestors_uris(entity_uri):
            if ancestor == target_uri:
                return True
        return False

    def ancestors(self, cls: str) -> List[str]:
        """Return a list of ancestor class local names for `cls` (excluding itself)."""

        cls_uri = self._resolve_class(cls)
        if not cls_uri:
            return []
        ancestors = [self._local_name(u) for u in self._ancestors_uris(cls_uri)]
        # Deduplicate while preserving order
        seen: Set[str] = set()
        result: List[str] = []
        for name in ancestors:
            if name and name not in seen:
                seen.add(name)
                result.append(name)
        return result

    def descendants(self, cls: str) -> List[str]:
        """Return a list of descendant class local names for `cls` (excluding itself)."""

        cls_uri = self._resolve_class(cls)
        if not cls_uri:
            return []
        descendants = [self._local_name(u) for u in self._descendants_uris(cls_uri)]
        seen: Set[str] = set()
        result: List[str] = []
        for name in descendants:
            if name and name not in seen:
                seen.add(name)
                result.append(name)
        return result

    def entails(self, subject: str, predicate: str, obj: str) -> bool:
        """Very small entailment helper.

        Currently supports:
        - `predicate` in {"is_a", "rdf:type"}: treat `subject` and `obj` as
          class identifiers and delegate to `is_a(subject, obj)`.

        This can be extended to support property hierarchies and other OWL
        constructs as needed.
        """

        if predicate in {"is_a", "rdf:type"}:
            return self.is_a(subject, obj)
        return False


__all__ = ["FormalKBConfig", "FormalReasoner", "FormalReasonerError"]
