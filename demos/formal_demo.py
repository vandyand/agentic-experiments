"""Demo script for the formal reasoning layer (Phase 3).

- Instantiates `FormalReasoner`.
- Uses either the configured OWL file (if present) or the built-in demo
  ontology (Human → Mammal → Animal).
- Prints example outputs for:
  - `is_a("Human", "Animal")`
  - `ancestors("Human")`
  - `descendants("Animal")`
  - `entails("Human", "is_a", "Animal")`
"""

from __future__ import annotations

from pathlib import Path
from pprint import pprint
import os
import sys

# Ensure repo root is on sys.path when running as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Prefer the real KBpedia file by default if available.
_kbpedia_n3 = ROOT / "data" / "formal" / "kbpedia_reference_concepts.n3"
if "FORMAL_KB_PATH" not in os.environ and _kbpedia_n3.is_file():
    os.environ["FORMAL_KB_PATH"] = str(_kbpedia_n3)

from formal_reasoner import FormalReasoner, FormalReasonerError  # noqa: E402


def main() -> None:
    try:
        fr = FormalReasoner()
    except FormalReasonerError as exc:  # pragma: no cover - env-specific
        print(f"Failed to initialize FormalReasoner: {exc}")
        return

    print("=== Formal reasoning demo ===\n")

    # Demo class names are for the built-in ontology; if a real OWL file is
    # loaded instead, these may or may not exist, but this still exercises
    # the code paths.
    print("is_a('Human', 'Animal'):")
    print(fr.is_a("Human", "Animal"))

    print("\nAncestors of 'Human':")
    pprint(fr.ancestors("Human"))

    print("\nDescendants of 'Animal':")
    pprint(fr.descendants("Animal"))

    print("\nEntails('Human', 'is_a', 'Animal'):")
    print(fr.entails("Human", "is_a", "Animal"))


if __name__ == "__main__":
    main()
