"""Create a small development subset from the Wikidata JSON dump.

We treat the raw dump as JSON Lines (one entity per line). This script keeps
only the first N entities with Q-IDs and writes them out as JSON Lines to the
output path, suitable for fast, local import testing.

Usage:
    python scripts/filter_wikidata_subset.py \\
        --input data/wikidata/raw/latest-all.json \\
        --output data/wikidata/processed/dev-subset.jsonl \\
        --max-entities 50000
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import gzip


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-entities", type=int, default=50000)
    args = parser.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)

    kept = 0
    line_no = 0
    # Support both plain JSON and .gz; in both cases we stream line-by-line.
    opener = gzip.open if args.input.suffix == ".gz" else open

    with opener(args.input, "rt", encoding="utf-8", errors="ignore") as in_f, args.output.open(
        "w", encoding="utf-8"
    ) as out_f:
        for raw in in_f:
            line_no += 1
            if kept >= args.max_entities:
                break
            line = raw.strip()
            if not line:
                continue
            # Some dumps may wrap entities in an array; we only care about
            # standalone JSON objects representing entities.
            if line in ("[", "]", ","):
                continue
            if line.endswith(","):
                line = line[:-1]
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            qid = obj.get("id") or ""
            if not qid.startswith("Q"):
                continue
            out_f.write(json.dumps(obj, ensure_ascii=False) + "\n")
            kept += 1

    print(f"Wrote {kept} entities to {args.output}")


if __name__ == "__main__":
    main()
