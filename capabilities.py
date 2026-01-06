import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class EffectSchema:
    kind: str
    summary_schema: Dict[str, Any]


@dataclass
class Implementation:
    kind: str


@dataclass
class CapabilitySpec:
    capability_id: str
    name: str
    description: str
    tags: List[str]
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]
    effect_schemas: List[EffectSchema]
    implementation: Implementation


class CapabilityRegistry:
    """In-memory registry for CapabilitySpec objects, backed by an index file."""

    def __init__(self) -> None:
        self._by_id: Dict[str, CapabilitySpec] = {}

    def register(self, spec: CapabilitySpec) -> None:
        self._by_id[spec.capability_id] = spec

    def get(self, capability_id: str) -> Optional[CapabilitySpec]:
        return self._by_id.get(capability_id)

    def all(self) -> List[CapabilitySpec]:
        return list(self._by_id.values())

    @classmethod
    def from_index(cls, index_path: Path) -> "CapabilityRegistry":
        """Create a registry by loading all capabilities listed in an index JSON file.

        The index file shape is:
        {
          "capabilities": [
            "schemas/examples/send_invoice_email_capability.json",
            ...
          ]
        }
        """
        index_path = index_path.resolve()
        # For schemas/capabilities/index.json, repo root is two levels up.
        root = index_path.parents[2]
        index_data = _load_json(index_path)
        registry = cls()

        for rel in index_data.get("capabilities", []):
            cap_path = (root / rel).resolve()
            if not cap_path.is_file():
                # Skip missing entries but continue loading the rest.
                continue
            spec = load_capability(cap_path)
            registry.register(spec)

        return registry


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_capability(path: Path) -> CapabilitySpec:
    """Load a CapabilitySpec JSON file into a dataclass."""
    data = _load_json(path)

    effects = [
        EffectSchema(
            kind=e["kind"],
            summary_schema=e.get("summary_schema", {}),
        )
        for e in data.get("effect_schemas", [])
    ]

    impl_data = data.get("implementation", {})
    impl = Implementation(kind=impl_data.get("kind", "other"))

    return CapabilitySpec(
        capability_id=data["capability_id"],
        name=data["name"],
        description=data["description"],
        tags=data.get("tags", []),
        input_schema=data.get("input_schema", {}),
        output_schema=data.get("output_schema", {}),
        effect_schemas=effects,
        implementation=impl,
    )


if __name__ == "__main__":
    # Smoke test: load all capabilities listed in the on-disk index, if present.
    root = Path(__file__).resolve().parent
    index = root / "schemas" / "capabilities" / "index.json"

    if index.is_file():
        registry = CapabilityRegistry.from_index(index)
        caps = registry.all()
        if not caps:
            print("Capability index loaded but contains no existing capability files.")
        else:
            print(f"Loaded {len(caps)} capabilities from index:")
            for spec in caps:
                tags = ", ".join(spec.tags) or "(none)"
                print(f"- {spec.capability_id}: {spec.name} [{tags}] impl={spec.implementation.kind}")
    else:
        print("No capability index found; nothing to load.")

