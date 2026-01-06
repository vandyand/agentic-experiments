"""Schemaon capabilities and memory wrapper.

This module provides a small, generic wrapper around `Schemaon` that
adds a *per-schemaon memory bank* of successful exemplars.

Design goals:

- Keep the core `Schemaon` type simple and unaware of memory.
- Allow any caller (ecosystem, demo, tool) to "upgrade" a Schemaon
  into a memory-augmented variant without changing Schemaon internals.
- Let intelligence accumulate over generations by:
  - Remembering high-fitness (task, code) exemplars.
  - Injecting those exemplars into the system prompt on future calls.
  - Inheriting exemplar memory when new solvers are spawned.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol

from .schemaon import Schemaon


@dataclass
class SchemaonCallContext:
    """Context object passed to capabilities around each Schemaon call."""

    schemaon: Schemaon
    input_data: Dict[str, Any]
    output_data: Optional[Dict[str, Any]] = None
    error: Optional[Exception] = None


class SchemaonCapability(Protocol):
    """Hook interface for modular Schemaon capabilities.

    Capabilities are composable units (memory, extra logging, curriculum
    shaping, etc.) that can wrap a Schemaon call without changing the
    core `Schemaon` implementation.
    """

    def before_call(self, ctx: SchemaonCallContext) -> None:  # pragma: no cover - simple hook
        ...

    def after_call(self, ctx: SchemaonCallContext) -> None:  # pragma: no cover - simple hook
        ...


@dataclass
class CapabilitySchemaon:
    """Host that runs a set of capabilities around a Schemaon.

    The `inner` Schemaon remains the single source of truth for:
    - id, input_schema, system_prompt, output_schema.

    `capabilities` are invoked for every `.process(...)` call with a
    shared `SchemaonCallContext`, allowing:
    - Pre/post prompt augmentation.
    - Extra logging, tracing, curriculum shaping, etc.
    """

    inner: Schemaon
    capabilities: List[SchemaonCapability] = field(default_factory=list)

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        ctx = SchemaonCallContext(schemaon=self.inner, input_data=input_data)

        for cap in self.capabilities:
            cap.before_call(ctx)

        try:
            ctx.output_data = self.inner.process(input_data)
        except Exception as e:  # noqa: BLE001
            ctx.error = e
            for cap in self.capabilities:
                cap.after_call(ctx)
            raise
        else:
            for cap in self.capabilities:
                cap.after_call(ctx)

        return ctx.output_data or {}


@dataclass
class MemoryCapability(SchemaonCapability):
    """Capability that injects exemplar memory into the system prompt.

    This acts as a small, per-schemaon "DNA" of successful (task, code)
    exemplars that can be surfaced as few-shot context on future calls.
    """

    exemplars: List[Dict[str, str]] = field(default_factory=list)
    max_exemplars: int = 7
    role_hint: str = "tasks"

    # Internal, per-call state (not persisted across calls).
    _base_prompt: Optional[str] = None

    def before_call(self, ctx: SchemaonCallContext) -> None:
        if not self.exemplars:
            return

        schemaon = ctx.schemaon
        base_prompt = schemaon.system_prompt
        self._base_prompt = base_prompt

        augmented = base_prompt + (
            "\n\nHere are solutions you wrote for similar "
            f"{self.role_hint} in the past:\n"
        )
        for ex in self.exemplars:
            augmented += "\n---\n"
            task_id = ex.get("task_id")
            if task_id:
                augmented += f"Task ID: {task_id}\n"
            desc = ex.get("description")
            if desc:
                augmented += f"Description: {desc}\n"
            constraint = ex.get("constraint")
            if constraint:
                augmented += f"Constraint: {constraint}\n"
            code = ex.get("code") or ""
            augmented += "Code:\n" + code + "\n"

        schemaon.system_prompt = augmented

    def after_call(self, ctx: SchemaonCallContext) -> None:
        # Restore the original prompt if we modified it.
        if self._base_prompt is not None:
            ctx.schemaon.system_prompt = self._base_prompt
            self._base_prompt = None


def add_exemplar_if_good(
    memory_capability: MemoryCapability,
    *,
    task_id: str,
    description: str,
    code: str,
    score: float,
    constraint: Optional[str] = None,
    threshold: float = 0.99,
) -> None:
    """Append a (task, code) exemplar to memory if performance is high.

    Parameters
    ----------
    memory_capability:
        The memory capability whose exemplar list should be updated.
    task_id, description:
        Identifiers and natural language context for the task.
    code:
        The solver code that achieved the given score.
    score:
        Fitness score in [0, 1]; only scores >= threshold are stored.
    constraint:
        Optional extra context (e.g., graph constraint string).
    threshold:
        Minimum score required to store an exemplar.
    """

    if score < threshold:
        return
    if not code or not code.strip():
        return

    exemplar: Dict[str, str] = {
        "task_id": task_id,
        "description": description,
        "code": code,
    }
    if constraint is not None:
        exemplar["constraint"] = constraint

    memory_capability.exemplars.append(exemplar)
    if len(memory_capability.exemplars) > memory_capability.max_exemplars:
        # Simple FIFO forgetting; more elaborate policies can be added later.
        memory_capability.exemplars.pop(0)


__all__ = [
    "SchemaonCallContext",
    "SchemaonCapability",
    "CapabilitySchemaon",
    "MemoryCapability",
    "add_exemplar_if_good",
]


