#!/usr/bin/env bash
set -euo pipefail

# Helper to download the Wikidata JSON dump into data/wikidata/raw.
# IMPORTANT: we do NOT fully decompress to disk (would exceed 1TB).
# Instead, downstream tools stream directly from the .gz file using
# gzip-aware readers.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RAW_DIR="$ROOT_DIR/data/wikidata/raw"

mkdir -p "$RAW_DIR"
cd "$RAW_DIR"

DUMP_URL="https://dumps.wikimedia.org/wikidatawiki/entities/latest-all.json.gz"
DUMP_GZ="latest-all.json.gz"

echo "Downloading $DUMP_URL ..."
if [ ! -f "$DUMP_GZ" ]; then
  curl -L "$DUMP_URL" -o "$DUMP_GZ"
else
  echo "File $DUMP_GZ already exists, skipping download."
fi

echo "Done. Compressed dump available at $RAW_DIR/$DUMP_GZ"