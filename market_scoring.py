from __future__ import annotations

"""Score market corpus items for novelty and goal alignment.

This module reads `runs/market_corpus.jsonl`, computes a few simple scores for
each record (novelty based on domain frequency, alignment via a local LLM), and
writes results to `runs/market_resources_scored.jsonl`.

Scores are intentionally lightweight and interpretable so they can guide later
query generation and sampling:

  - novelty_score: 1.0 for first-seen domains, decaying for repeated domains.
  - domain_count: how many times this domain appears in the corpus.
  - alignment_score: [0, 1] estimated via llama3.2 for how well the item
    matches the research goal:
      (1) mostly online/structured,
      (2) repetitive enough to automate,
      (3) clearly monetizable.
"""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

from local_llm import llama3_2_complete


ROOT = Path(__file__).resolve().parent
CORPUS_PATH = ROOT / "runs" / "market_corpus.jsonl"
SCORED_PATH = ROOT / "runs" / "market_resources_scored.jsonl"


def _iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _extract_domain(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        parsed = urlparse(url)
        if not parsed.netloc:
            return None
        return parsed.netloc.lower()
    except Exception:
        return None


def _collect_domain_counts(records: List[Dict[str, Any]]) -> Counter:
    counts: Counter = Counter()
    for rec in records:
        url = rec.get("url")
        domain = _extract_domain(url)
        if domain:
            counts[domain] += 1
    return counts


def _compute_novelty(domain: Optional[str], counts: Counter) -> Tuple[float, int]:
    if not domain:
        # Neutral novelty for items without URLs.
        return 0.5, 0
    total = counts[domain]
    # Higher novelty for rare domains; 1.0 for singletons, decays as count grows.
    novelty = 1.0 / (1.0 + (total - 1) / 3.0)  # simple decay with scale factor 3
    return float(novelty), int(total)


def _llm_alignment_score(title: str, text: str) -> float:
    """Ask a local llama3.2 model to score alignment in [0,1].

    We deliberately avoid strict JSON here and instead parse the first float-like
    token from the response, falling back to 0.5 on failure.
    """

    goal = (
        "We are looking for categories of digital services that are:\n"
        "  (1) mostly online/structured,\n"
        "  (2) repetitive enough to automate,\n"
        "  (3) clearly monetizable.\n"
    )
    prompt = (
        f"{goal}\n"
        "Given the following snippet from a marketplace or web page,\n"
        "rate how well it matches these criteria on a scale from 0.0 to 1.0.\n"
        "Respond with ONLY a single decimal number between 0.0 and 1.0.\n\n"
        f"TITLE: {title or '(none)'}\n\n"
        f"TEXT SNIPPET:\n{text[:800]}\n"
    )

    try:
        resp = llama3_2_complete(prompt, temperature=0.0, max_tokens=32)
    except Exception:
        return 0.5

    # Extract first float-like token.
    m = re.search(r"([01](?:\.\d+)?)", resp)
    if not m:
        return 0.5
    try:
        val = float(m.group(1))
    except ValueError:
        return 0.5
    # Clamp to [0, 1].
    return float(max(0.0, min(1.0, val)))


def _get_last_scored_index(path: Path) -> int:
    """Return the maximum corpus_index seen in the scored file, or -1 if none."""

    if not path.is_file():
        return -1
    last_idx = -1
    for line in _iter_jsonl(path):
        try:
            ci = int(line.get("corpus_index", -1))
        except (TypeError, ValueError):
            continue
        if ci > last_idx:
            last_idx = ci
    return last_idx


def score_corpus(max_items: Optional[int] = None, incremental: bool = False) -> int:
    """Score corpus items and write to SCORED_PATH.

    Returns the number of scored records written.
    """

    records = list(_iter_jsonl(CORPUS_PATH))
    if max_items is not None:
        records = records[:max_items]

    if not records:
        return 0

    domains = _collect_domain_counts(records)

    SCORED_PATH.parent.mkdir(parents=True, exist_ok=True)
    written = 0

    # If incremental, only score corpus items beyond the last scored index and
    # append to the existing scored file. Otherwise, overwrite from scratch.
    start_idx = 0
    mode = "w"
    if incremental:
        last_idx = _get_last_scored_index(SCORED_PATH)
        start_idx = last_idx + 1
        mode = "a"

    with SCORED_PATH.open(mode, encoding="utf-8") as f:
        for idx, rec in enumerate(records):
            if idx < start_idx:
                continue

            url = rec.get("url")
            domain = _extract_domain(url)
            novelty_score, domain_count = _compute_novelty(domain, domains)
            title = str(rec.get("title") or "")
            text = str(rec.get("extracted_text") or "")

            alignment_score = _llm_alignment_score(title, text)

            out = {
                "corpus_index": idx,
                "ts": rec.get("ts"),
                "source": rec.get("source"),
                "kind": rec.get("kind"),
                "url": url,
                "title": title,
                "novelty_score": novelty_score,
                "domain": domain,
                "domain_count": domain_count,
                "alignment_score": alignment_score,
            }
            f.write(json.dumps(out) + "\n")
            written += 1

    return written


if __name__ == "__main__":
    count = score_corpus()
    print(json.dumps({"scored_items": count}, indent=2))

