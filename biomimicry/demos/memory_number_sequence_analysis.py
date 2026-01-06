"""Analysis script for the memory-aware numeric demo.

This is a small Phase 3.3 helper that:

- Reads `runs/biomimicry/workspace.jsonl` brain tick traces.
- Filters to `task_type == "number_sequence"`.
- Extracts:
  - The numeric sequence from `sensory_input["sequence"]` (if present).
  - The ground-truth next integer where available (from the sequence demo pattern).
  - The winner column’s predicted integer and judge `overall_score`.
- Groups by sequence pattern and compares:
  - First occurrence vs. later repeats.
  - Accuracy (did the winner predict the correct next integer?).
  - Average `overall_score` on first vs. repeat exposures.

Usage (after running the memory demo at least once):

    python -m biomimicry.demos.memory_number_sequence_analysis
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from biomimicry import WORKSPACE_LOG_PATH


def _load_traces(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        raise SystemExit(
            f"No workspace log found at {path!s}. "
            "Run `memory_number_sequence_demo` first to generate traces."
        )

    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                # Skip malformed lines but keep going.
                continue


def _expected_next_for_sequence(seq: List[int]) -> int | None:
    """Heuristic to recover expected next integer for the demo sequences.

    For the current memory_number_sequence_demo, sequences are simple
    arithmetic progressions and we know the small set used. This helper
    keeps the logic local so we can evolve it later if needed.
    """

    if not seq:
        return None
    if len(seq) < 2:
        return None

    # Use last - first / (len-1) as an approximate step and assume arithmetic.
    step = seq[-1] - seq[0]
    if len(seq) > 1:
        step //= max(1, len(seq) - 1)
    return seq[-1] + step


def _extract_predicted_int(output: Dict[str, Any]) -> int | None:
    """Best-effort integer extraction, mirroring the demo's logic."""

    pred = output.get("prediction")
    if isinstance(pred, (int, float)):
        try:
            return int(pred)
        except (TypeError, ValueError):
            pass

    if isinstance(pred, str):
        s = pred.strip()
        try:
            return int(s)
        except ValueError:
            import re

            try:
                ints = [int(m) for m in re.findall(r"-?\d+", s)]
            except ValueError:
                ints = []
            if ints:
                return ints[-1]

    action_vote = output.get("action_vote") or {}
    if isinstance(action_vote, dict):
        val = action_vote.get("value")
        if isinstance(val, (int, float)):
            try:
                return int(val)
            except (TypeError, ValueError):
                pass
        if isinstance(val, dict) and "value" in val:
            try:
                return int(val["value"])
            except (TypeError, ValueError):
                pass

    return None


def _analyze(traces: Iterable[Dict[str, Any]]) -> None:
    """Analyze first-vs-repeat behavior using workspace + hippocampus metadata.

    We reconstruct episodes primarily from the hippocampus metadata embedded
    in `global_broadcast.memory_context[*].metadata`, which includes:
    - tick
    - sensory_input (with the numeric sequence)
    - winner_output / winner_rubric at the time of storage
    - global_broadcast (so we can see whether memory was available then)
    """

    class Episode:
        __slots__ = (
            "tick",
            "sequence",
            "expected",
            "pred_int",
            "overall_score",
            "has_memory",
        )

        def __init__(
            self,
            tick: int,
            sequence: Tuple[int, ...] | None = None,
            expected: int | None = None,
            pred_int: int | None = None,
            overall_score: float = 0.0,
            has_memory: bool = False,
        ) -> None:
            self.tick = tick
            self.sequence = sequence
            self.expected = expected
            self.pred_int = pred_int
            self.overall_score = overall_score
            self.has_memory = has_memory

    # First, reconstruct episodes by tick using both the trace itself and the
    # hippocampus metadata contained in its memory_context.
    episodes_by_tick: Dict[int, Episode] = {}

    for trace in traces:
        if trace.get("task_type") != "number_sequence":
            continue

        tick_val = trace.get("tick")
        try:
            tick = int(tick_val)
        except (TypeError, ValueError):
            continue

        global_broadcast = trace.get("global_broadcast") or {}
        memory_context = global_broadcast.get("memory_context") or []
        has_memory = bool(memory_context)

        winner = trace.get("winner") or {}
        winner_output = winner.get("output") or {}
        winner_rubric = winner.get("rubric") or {}
        overall_score = float(winner_rubric.get("overall_score", 0.0) or 0.0)
        pred_int = _extract_predicted_int(winner_output)

        ep = episodes_by_tick.get(tick)
        if ep is None:
            ep = Episode(tick=tick)
            episodes_by_tick[tick] = ep

        # Update episode with whatever we can observe from the trace.
        ep.overall_score = overall_score
        ep.pred_int = pred_int
        ep.has_memory = has_memory

        # Now incorporate any hippocampus metadata present in memory_context.
        for recall in memory_context:
            meta = recall.get("metadata") or {}
            meta_tick_val = meta.get("tick")
            try:
                meta_tick = int(meta_tick_val)
            except (TypeError, ValueError):
                continue

            m_ep = episodes_by_tick.get(meta_tick)
            if m_ep is None:
                m_ep = Episode(tick=meta_tick)
                episodes_by_tick[meta_tick] = m_ep

            # Fill from metadata if available.
            sensory_input = meta.get("sensory_input") or {}
            if isinstance(sensory_input, dict):
                seq = sensory_input.get("sequence")
                if isinstance(seq, list) and all(isinstance(x, int) for x in seq):
                    seq_t = tuple(seq)
                    m_ep.sequence = seq_t
                    m_ep.expected = _expected_next_for_sequence(list(seq_t))

            m_winner_output = meta.get("winner_output") or {}
            m_winner_rubric = meta.get("winner_rubric") or {}
            m_global_broadcast = meta.get("global_broadcast") or {}

            m_ep.pred_int = _extract_predicted_int(m_winner_output)
            m_ep.overall_score = float(m_winner_rubric.get("overall_score", 0.0) or 0.0)
            m_ep.has_memory = bool((m_global_broadcast.get("memory_context") or []))

    # Aggregate by sequence where we have enough information.
    # Key: tuple(sequence) -> list of (tick, is_correct, overall_score, has_memory)
    per_sequence: Dict[Tuple[int, ...], List[Tuple[int, bool, float, bool]]] = defaultdict(list)

    for ep in episodes_by_tick.values():
        if ep.sequence is None or ep.expected is None or ep.pred_int is None:
            continue
        is_correct = ep.pred_int == ep.expected
        per_sequence[ep.sequence].append(
            (ep.tick, is_correct, ep.overall_score, ep.has_memory)
        )

    if not per_sequence:
        print("No analyzable number_sequence traces found in workspace log.")
        return

    print("=== Memory-Aware Numeric Demo Analysis ===")
    print(f"Total distinct sequences: {len(per_sequence)}")
    print()

    global_first_correct = 0
    global_first_total = 0
    global_repeat_correct = 0
    global_repeat_total = 0

    for seq, episodes in sorted(per_sequence.items(), key=lambda kv: kv[0]):
        # Sort by tick to get first vs repeats.
        episodes_sorted = sorted(episodes, key=lambda e: e[0])
        first = episodes_sorted[0]
        repeats = episodes_sorted[1:]

        first_tick, first_correct, first_score, first_has_memory = first
        first_str = "CORRECT" if first_correct else "INCORRECT"

        global_first_total += 1
        if first_correct:
            global_first_correct += 1

        repeat_correct = sum(1 for _, c, _, _ in repeats if c)
        repeat_total = len(repeats)
        avg_repeat_score = (
            sum(s for _, _, s, _ in repeats) / repeat_total if repeat_total else 0.0
        )
        any_memory_on_repeats = any(h for _, _, _, h in repeats)

        global_repeat_total += repeat_total
        global_repeat_correct += repeat_correct

        print(f"Sequence {list(seq)}:")
        print(
            f"  First tick={first_tick}, result={first_str}, "
            f"overall_score={first_score:.3f}, has_memory={first_has_memory}"
        )
        if repeat_total:
            print(
                f"  Repeats: {repeat_correct}/{repeat_total} correct, "
                f"avg overall_score={avg_repeat_score:.3f}, "
                f"any_memory_on_repeats={any_memory_on_repeats}"
            )
        else:
            print("  Repeats: none")
        print()

    print("=== Global Summary ===")
    if global_first_total:
        print(
            f"First exposures:  {global_first_correct}/{global_first_total} correct "
            f"({100.0 * global_first_correct / global_first_total:.1f}%)"
        )
    else:
        print("First exposures: none")

    if global_repeat_total:
        print(
            f"Repeat exposures: {global_repeat_correct}/{global_repeat_total} correct "
            f"({100.0 * global_repeat_correct / global_repeat_total:.1f}%)"
        )
    else:
        print("Repeat exposures: none")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Analyze memory-aware numeric workspace traces for first-vs-repeat performance."
    )
    parser.parse_args()

    traces = _load_traces(WORKSPACE_LOG_PATH)
    _analyze(traces)


if __name__ == "__main__":
    main()

