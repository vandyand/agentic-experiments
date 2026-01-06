"""Stream Wikidata JSON entities into Memgraph in batches.

Implements the ingestion plan from docs/wikidata-memgraph-ingest-plan.md,
adapted to the JSON dump (`latest-all.json.gz`):

- Reads either the full JSON dump or a smaller dev subset (JSON Lines).
- Parses entities line-by-line (streaming, not in-memory).
- Distinguishes item→item claims (edges) vs literal claims (node props).
- Writes nodes and edges to Memgraph in batches using MERGE.
- Maintains a simple JSON state file for resumability.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import gzip
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from neo4j import GraphDatabase
from neo4j.exceptions import TransientError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("wikidata_import")


def load_config(path: Path) -> Dict[str, Any]:
    import yaml

    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    tmp.replace(path)


def iter_entities(path: Path, start_line: int = 0) -> Iterable[Tuple[int, Dict[str, Any]]]:
    """Yield (line_number, entity_dict) from a JSON/JSONL Wikidata dump.

    We treat the file as JSON Lines, but also tolerate dumps that wrap the
    entities in a JSON array by skipping non-object lines like '[' and ']'.
    """

    # For .gz we stream-decompress; for plain JSON/JSONL we open normally.
    opener = gzip.open if path.suffix == ".gz" else open

    with opener(path, "rt", encoding="utf-8", errors="ignore") as f:
        for lineno, raw in enumerate(f, start=1):
            if lineno <= start_line:
                continue
            line = raw.strip()
            if not line:
                continue
            if line in ("[", "]", ","):
                continue
            if line.endswith(","):
                line = line[:-1]
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            yield lineno, obj


def process_entity(
    entity: Dict[str, Any],
    property_whitelist: Optional[Set[str]] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Convert a Wikidata JSON entity into a node op + relationship ops.

    Node op:  {"id": qid, "label": ..., "description": ..., "claims": {...}}
    Rel ops:  [{"source_id": qid, "target_id": qid2, "pid": "P31"}, ...]
    """

    qid = entity.get("id")
    if not isinstance(qid, str) or not qid.startswith("Q"):
        return {}, []

    labels = entity.get("labels", {})
    descriptions = entity.get("descriptions", {})
    label_en = labels.get("en", {}).get("value", qid)
    desc_en = descriptions.get("en", {}).get("value", "")

    node_op: Dict[str, Any] = {
        "id": qid,
        "label": label_en,
        "description": desc_en,
        "claims": {},
    }

    rel_ops: List[Dict[str, Any]] = []

    claims = entity.get("claims", {}) or {}
    for pid, claim_list in claims.items():
        # If a property whitelist is configured, skip everything else.
        if property_whitelist and pid not in property_whitelist:
            continue
        if not isinstance(claim_list, list):
            continue
        for claim in claim_list:
            mainsnak = claim.get("mainsnak") or {}
            if mainsnak.get("snaktype") != "value":
                continue
            dv = mainsnak.get("datavalue") or {}
            value = dv.get("value")

            # Entity-valued claim → relationship
            if isinstance(value, dict) and (
                "id" in value or "numeric-id" in value
            ):
                target_qid = value.get("id")
                if not target_qid and "numeric-id" in value:
                    target_qid = f"Q{value['numeric-id']}"
                if isinstance(target_qid, str) and target_qid.startswith("Q"):
                    rel_ops.append(
                        {
                            "source_id": qid,
                            "target_id": target_qid,
                            "pid": pid,
                        }
                    )
                continue

            # Otherwise treat as a literal → store in claims map as string
            lit = str(value)
            # Some properties can have many values; store as list
            claims_map = node_op["claims"]
            if pid in claims_map:
                existing = claims_map[pid]
                if isinstance(existing, list):
                    existing.append(lit)
                else:
                    claims_map[pid] = [existing, lit]
            else:
                claims_map[pid] = lit

    return node_op, rel_ops


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("config/kb.yaml"))
    parser.add_argument("--input", type=Path)
    parser.add_argument("--mode", choices=["subset", "full"], default=None)
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--max-lines",
        type=int,
        default=0,
        help="Optional hard cap on number of input lines/entities to process (0 = no limit).",
    )
    args = parser.parse_args()

    cfg = load_config(args.config)

    wikicfg = cfg.get("wikidata", {})
    mode = args.mode or wikicfg.get("mode", "subset")
    if args.input:
        input_path = args.input
    else:
        input_path = Path(wikicfg["subset_path"] if mode == "subset" else wikicfg["raw_path"])

    batch_size = args.batch_size or int(wikicfg.get("batch_size", 10000))
    state_path = Path(wikicfg.get("resume_state_path", "./data/wikidata/processed/import_state.json"))

    approx_total_entities = int(wikicfg.get("approx_total_entities", 0) or 0)
    prop_whitelist_cfg = wikicfg.get("property_whitelist") or []
    property_whitelist: Optional[Set[str]] = set(prop_whitelist_cfg) if prop_whitelist_cfg else None

    memcfg = cfg.get("memgraph", {})
    uri = memcfg.get("uri", "bolt://localhost:7687")
    username = memcfg.get("username") or None
    password = memcfg.get("password") or None

    logger.info("Input: %s (mode=%s)", input_path, mode)
    logger.info("Batch size: %d", batch_size)
    logger.info("State file: %s", state_path)

    state = load_state(state_path) if args.resume else {}
    start_line = 0
    # Track cumulative progress across resumes
    entities_seen = 0
    rels_seen = 0
    if state and state.get("input_path") == str(input_path):
        start_line = int(state.get("lines_processed", 0))
        entities_seen = int(state.get("entities_seen", 0))
        rels_seen = int(state.get("rels_seen", 0))
        logger.info("Resuming from line %d", start_line)

    driver = GraphDatabase.driver(uri, auth=(username, password) if username else None, encrypted=False)

    lines_processed = start_line
    max_lines = int(args.max_lines or 0)

    batch_nodes: List[Dict[str, Any]] = []
    batch_rels: List[Dict[str, Any]] = []

    start_time = time.time()

    def flush_batch() -> None:
        nonlocal batch_nodes, batch_rels
        if not batch_nodes and not batch_rels:
            return

        elapsed = max(time.time() - start_time, 1e-6)
        progress_pct = (
            min(100.0, 100.0 * entities_seen / approx_total_entities)
            if approx_total_entities
            else 0.0
        )
        eta_str = ""
        if approx_total_entities and entities_seen:
            remaining = max(approx_total_entities - entities_seen, 0)
            ents_per_sec = entities_seen / elapsed
            if ents_per_sec > 0:
                eta_sec = remaining / ents_per_sec
                # Coarse ETA in hours
                eta_hours = eta_sec / 3600.0
                eta_str = f", ETA≈{eta_hours:.1f}h"

        logger.info(
            "Flushing batch: %d nodes, %d rels (total_lines=%d, total_entities=%d, total_rels=%d, %.0f lines/s, %.0f ents/s, %.3f%%%s)",
            len(batch_nodes),
            len(batch_rels),
            lines_processed,
            entities_seen,
            rels_seen,
            lines_processed / elapsed,
            entities_seen / elapsed if entities_seen else 0.0,
            progress_pct,
            eta_str,
        )

        # Copy current batch and clear buffers so that on retries/splits we
        # don't accidentally re-append to the same lists.
        nodes_to_flush = batch_nodes
        rels_to_flush = batch_rels
        batch_nodes = []
        batch_rels = []

        def _execute_batch(nodes: List[Dict[str, Any]], rels: List[Dict[str, Any]]) -> None:
            with driver.session() as session:
                if nodes:
                    session.run(
                        """
                        UNWIND $nodes AS node
                        MERGE (n:Item {id: node.id})
                        SET n.label = node.label,
                            n.description = node.description,
                            n.claims = node.claims
                        """,
                        nodes=nodes,
                    ).consume()
                if rels:
                    session.run(
                        """
                        UNWIND $rels AS rel
                        MERGE (a:Item {id: rel.source_id})
                        MERGE (b:Item {id: rel.target_id})
                        CREATE (a)-[:PGENERIC {pid: rel.pid}]->(b)
                        """,
                        rels=rels,
                    ).consume()

        def _flush_with_retry(
            nodes: List[Dict[str, Any]],
            rels: List[Dict[str, Any]],
            depth: int = 0,
        ) -> None:
            # Base case: nothing to do
            if not nodes and not rels:
                return

            max_retries = 3
            delay = 1.0
            for attempt in range(1, max_retries + 1):
                try:
                    _execute_batch(nodes, rels)
                    return
                except TransientError as exc:
                    if attempt == max_retries:
                        # If we hit persistent transient errors, try splitting
                        # the batch into smaller chunks a few times before
                        # giving up entirely.
                        if depth < 3 and (len(nodes) + len(rels)) > 1:
                            mid_nodes = len(nodes) // 2
                            mid_rels = len(rels) // 2
                            logger.warning(
                                "Persistent TransientError at depth %d; "
                                "splitting batch into smaller chunks. Error: %s",
                                depth,
                                exc,
                            )
                            _flush_with_retry(nodes[:mid_nodes], rels[:mid_rels], depth + 1)
                            _flush_with_retry(nodes[mid_nodes:], rels[mid_rels:], depth + 1)
                            return
                        logger.error(
                            "Failed to flush batch after %d retries at depth %d due to transient error: %s",
                            max_retries,
                            depth,
                            exc,
                        )
                        raise
                    logger.warning(
                        "TransientError during batch flush (attempt %d/%d, depth %d): %s; retrying in %.1fs",
                        attempt,
                        max_retries,
                        depth,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
                    delay *= 2

        _flush_with_retry(nodes_to_flush, rels_to_flush)

    try:
        for lineno, entity in iter_entities(input_path, start_line=start_line):
            lines_processed = lineno
            node_op, rel_ops = process_entity(entity, property_whitelist=property_whitelist)
            if node_op:
                batch_nodes.append(node_op)
                entities_seen += 1
            if rel_ops:
                batch_rels.extend(rel_ops)
                rels_seen += len(rel_ops)

            if (len(batch_nodes) + len(batch_rels)) >= batch_size:
                flush_batch()
                save_state(
                    state_path,
                    {
                        "input_path": str(input_path),
                        "lines_processed": lines_processed,
                        "entities_seen": entities_seen,
                        "rels_seen": rels_seen,
                    },
                )

            if max_lines and lines_processed >= max_lines:
                logger.info("Reached max-lines limit (%d); stopping early.", max_lines)
                break

        # Final flush
        flush_batch()
        save_state(
            state_path,
            {
                "input_path": str(input_path),
                "lines_processed": lines_processed,
                "entities_seen": entities_seen,
                "rels_seen": rels_seen,
            },
        )

        logger.info("Done. Processed ~%d lines", lines_processed)
    finally:
        driver.close()


if __name__ == "__main__":
    main()
