from __future__ import annotations

"""Shared append-only corpus for market research.

This module defines a minimal JSONL-based corpus for raw research artefacts
discovered by crawler / Playwright / web_research agents. It is intentionally
simple: each record is a dict with a small, documented schema and is written
to `runs/market_corpus.jsonl` for later sampling, structuring, and analysis.

Schema (informal):
  {
    "ts": ISO8601 timestamp (UTC),
    "source": str,          # e.g. "fiverr", "upwork", "google", "direct_url"
    "kind": str,            # e.g. "search_result", "gig_listing", "category_page"
    "url": str?,            # canonical URL if known
    "title": str?,          # title or headline if available
    "raw_html": str?,       # optional raw HTML (may be large)
    "extracted_text": str?, # plain-text content / summary
    "context": {            # free-form extra fields (marketplace, price, etc.)
        ...
    }
  }

Higher-level structures (e.g. ServiceOffering tables, embeddings) should be
derived from this corpus rather than mixing concerns here.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


ROOT = Path(__file__).resolve().parent
CORPUS_PATH = ROOT / "runs" / "market_corpus.jsonl"


def _append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def log_corpus_item(
    *,
    source: str,
    kind: str,
    url: Optional[str] = None,
    title: Optional[str] = None,
    raw_html: Optional[str] = None,
    extracted_text: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> None:
    """Append a single research artefact to the shared market corpus."""

    rec: Dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "kind": kind,
    }
    if url:
        rec["url"] = url
    if title:
        rec["title"] = title
    if raw_html:
        rec["raw_html"] = raw_html
    if extracted_text:
        rec["extracted_text"] = extracted_text
    if context:
        rec["context"] = context

    _append_jsonl(CORPUS_PATH, rec)


__all__ = ["CORPUS_PATH", "log_corpus_item"]

