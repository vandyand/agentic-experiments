"""Evolution – tournament and prompt-mutation scaffold.

Phase 0:
    - Define a very small public API for running tournaments.
    - Leave the internal scoring, mutation, and selection policies for Phase 4.

The eventual responsibilities:

- Track per-column fitness over tasks (using LLM-as-judge scores).
- Run self-play style tournaments on sampled task sets.
- Apply selection + mutation + crossover to column prompts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple

from . import EVOLUTION_LOG_PATH, ensure_runs_dir, ROOT
from .llm_backend import LLMBackendError, OpenAIJSONClient


@dataclass
class TaskTypeStats:
    """Lightweight per-task_type stats for a single column."""

    attempts: int = 0
    wins: int = 0
    total_overall_score: float = 0.0


@dataclass
class TournamentResult:
    """Summary of a tournament or offline fitness computation.

    Phase 4.2 keeps this intentionally simple: we derive fitness scores for
    each column from existing evolution stats / logs.
    """

    tasks_evaluated: int
    columns_considered: int
    fitness_by_column: Dict[str, float]


@dataclass
class ColumnStats:
    """Rolling performance statistics for a single column."""

    column_id: str
    tasks_attempted: int = 0
    tasks_won: int = 0
    tasks_lost: int = 0
    total_overall_score: float = 0.0
    by_task_type: Dict[str, TaskTypeStats] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "column_id": self.column_id,
            "tasks_attempted": self.tasks_attempted,
            "tasks_won": self.tasks_won,
            "tasks_lost": self.tasks_lost,
            "total_overall_score": self.total_overall_score,
            "by_task_type": {
                t: {
                    "attempts": sts.attempts,
                    "wins": sts.wins,
                    "total_overall_score": sts.total_overall_score,
                }
                for t, sts in self.by_task_type.items()
            },
        }


@dataclass
class EvolutionStats:
    """Phase 4.1: lightweight per-column performance tracking.

    This object is intended to be owned by a `GlobalWorkspace` instance:

    - On each tick, the workspace calls `record_tick(...)` with:
      - the tick id and task_type
      - the per-column outputs + rubrics
      - the winner column id
    - `EvolutionStats` keeps in-memory aggregates and also appends a compact
      per-tick summary row to `runs/biomimicry/evolution.jsonl`.

    Later phases (4.2+) will reuse these aggregates and/or the JSONL log to
    drive tournaments and prompt evolution.
    """

    columns: Dict[str, ColumnStats] = field(default_factory=dict)

    def _get_column_stats(self, column_id: str) -> ColumnStats:
        if column_id not in self.columns:
            self.columns[column_id] = ColumnStats(column_id=column_id)
        return self.columns[column_id]

    def record_tick(
        self,
        *,
        tick: int,
        task_type: str,
        per_column: List[Mapping[str, Any]],
        winner_column_id: str,
    ) -> None:
        """Update rolling stats and append a per-tick summary row.

        Parameters
        ----------
        tick:
            Brain tick identifier from `GlobalWorkspace`.
        task_type:
            Task type string (e.g. "number_sequence").
        per_column:
            List of per-column dicts as emitted by `GlobalWorkspace.tick`,
            each containing at least:
                - "column_id": str
                - "rubric": dict with "overall_score" number (0–1).
        winner_column_id:
            Column id selected as winner for this tick.
        """

        # First update in-memory aggregates.
        for entry in per_column:
            col_id = str(entry.get("column_id"))
            rubric = entry.get("rubric") or {}
            score_raw = rubric.get("overall_score", 0.0)
            try:
                score = float(score_raw or 0.0)
            except (TypeError, ValueError):
                score = 0.0

            stats = self._get_column_stats(col_id)
            stats.tasks_attempted += 1
            if col_id == winner_column_id:
                stats.tasks_won += 1
            else:
                stats.tasks_lost += 1
            stats.total_overall_score += score

            ts = stats.by_task_type.get(task_type)
            if ts is None:
                ts = TaskTypeStats()
                stats.by_task_type[task_type] = ts
            ts.attempts += 1
            if col_id == winner_column_id:
                ts.wins += 1
            ts.total_overall_score += score

        # Then append a compact per-tick summary to evolution.jsonl so that
        # later analysis and tournament logic can work offline if desired.
        summary_row = {
            "tick": tick,
            "task_type": task_type,
            "winner_column_id": winner_column_id,
            "columns": [],
            "aggregate_stats": {
                col_id: col_stats.to_dict() for col_id, col_stats in self.columns.items()
            },
        }
        for entry in per_column:
            col_id = str(entry.get("column_id"))
            rubric = entry.get("rubric") or {}
            score_raw = rubric.get("overall_score", 0.0)
            try:
                score = float(score_raw or 0.0)
            except (TypeError, ValueError):
                score = 0.0
            summary_row["columns"].append(
                {
                    "column_id": col_id,
                    "overall_score": score,
                    "is_winner": col_id == winner_column_id,
                }
            )

        ensure_runs_dir()
        EVOLUTION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with EVOLUTION_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(summary_row) + "\n")


def run_tournament(tasks: List[Dict[str, Any]]) -> TournamentResult:
    """Compute per-column fitness using existing evolution logs.

    Notes for Phase 4.2:
    - The `tasks` argument is accepted for future extensibility (e.g., to
      filter by task_type or provide new tasks to run), but the current
      implementation focuses on **offline fitness computation** using the
      stats accumulated in `evolution.jsonl`.
    - Each column's fitness is defined as:
        total_overall_score / max(1, tasks_attempted)
      where `overall_score` is the LLM-as-judge score in [0, 1].
    - Callers can use these fitness values to drive selection/mutation in
      later Phase 4.3 work.
    """

    # If no evolution log exists yet, return an empty result.
    if not EVOLUTION_LOG_PATH.exists():
        return TournamentResult(
            tasks_evaluated=0,
            columns_considered=0,
            fitness_by_column={},
        )

    # Aggregate per-column total score and attempts from the log.
    total_by_column: Dict[str, float] = {}
    attempts_by_column: Dict[str, int] = {}
    tasks_evaluated = 0

    with EVOLUTION_LOG_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue

            tasks_evaluated += 1
            columns = row.get("columns") or []
            for entry in columns:
                col_id = str(entry.get("column_id"))
                score_raw = entry.get("overall_score", 0.0)
                try:
                    score = float(score_raw or 0.0)
                except (TypeError, ValueError):
                    score = 0.0

                total_by_column[col_id] = total_by_column.get(col_id, 0.0) + score
                attempts_by_column[col_id] = attempts_by_column.get(col_id, 0) + 1

    fitness_by_column: Dict[str, float] = {}
    for col_id, total in total_by_column.items():
        attempts = attempts_by_column.get(col_id, 0)
        if attempts <= 0:
            fitness = 0.0
        else:
            fitness = total / attempts
        fitness_by_column[col_id] = fitness

    return TournamentResult(
        tasks_evaluated=tasks_evaluated,
        columns_considered=len(fitness_by_column),
        fitness_by_column=fitness_by_column,
    )


# --- Phase 4.3: Selection + mutation helpers ---------------------------------

def rank_columns_by_fitness(
    fitness_by_column: Dict[str, float]
) -> List[Tuple[str, float]]:
    """Return columns sorted by descending fitness.

    This is a thin helper over the `fitness_by_column` mapping provided by
    `run_tournament`.
    """

    return sorted(
        fitness_by_column.items(),
        key=lambda kv: kv[1],
        reverse=True,
    )


def select_columns_for_evolution(
    fitness_by_column: Dict[str, float],
    survivors_fraction: float = 0.2,
    replacement_fraction: float = 0.4,
) -> Tuple[List[str], List[str]]:
    """Select survivor and replacement column IDs based on fitness.

    Parameters
    ----------
    fitness_by_column:
        Mapping from column_id to fitness (e.g., from `run_tournament`).
    survivors_fraction:
        Fraction of top-performing columns to keep (e.g., 0.2 for top 20%).
    replacement_fraction:
        Fraction of lowest-performing columns to mark as replacement
        candidates (e.g., 0.4 for bottom 40%).

    Returns
    -------
    (survivors, replacements):
        - survivors: list of column_ids to keep.
        - replacements: list of column_ids to replace.
    """

    ranked = rank_columns_by_fitness(fitness_by_column)
    if not ranked:
        return [], []

    n = len(ranked)
    keep = max(1, int(round(n * survivors_fraction)))
    replace = max(1, int(round(n * replacement_fraction)))

    survivors = [col_id for col_id, _ in ranked[:keep]]
    replacements = [col_id for col_id, _ in ranked[-replace:]]

    # Ensure we don't accidentally mark all survivors as replacements.
    replacements = [cid for cid in replacements if cid not in survivors]
    return survivors, replacements


_MUTATION_SNIPPETS = [
    "Always explain your reasoning step by step.",
    "Double-check calculations before finalizing your answer.",
    "Prefer concise answers, but keep explanations clear.",
    "Explicitly state any assumptions you are making.",
    "Be skeptical about your own conclusions and briefly self-critique.",
]


def mutate_prompt(prompt: str, *, max_snippets: int = 1) -> str:
    """Mutate a column prompt, preferring an LLM-based mutation with fallback.

    Primary path:
    - Use `OpenAIJSONClient` with the vetted `prompt_evolution.schema.json`
      to ask `gpt-5-mini` for a refined / mutated prompt plus rationale.

    Fallback path:
    - Apply a simple deterministic mutation when the LLM call fails.
    """

    prompt = (prompt or "").strip()
    if not prompt:
        return prompt

    try:
        schema_path = ROOT / "schemas" / "biomimicry" / "prompt_evolution.schema.json"
        with schema_path.open("r", encoding="utf-8") as f:
            schema = json.load(f)
    except Exception:
        # If schema loading fails, fall back immediately.
        return _mutate_prompt_deterministic(prompt, max_snippets=max_snippets)

    system_prompt = (
        "You are evolving system prompts for Schemaon agents in a strict JSON-schema system.\n"
        "Each Schemaon has a fixed input/output JSON Schema contract that MUST NOT change.\n"
        "Given an existing Schemaon system prompt, propose a refined/mutated version that:\n"
        "- Preserves the Schemaon’s core role and intent.\n"
        "- Improves clarity, robustness, and alignment with numeric/code reasoning.\n"
        "- Does NOT change any JSON field names, required fields, or add/remove properties in the schema.\n"
        "You are ONLY allowed to change the natural-language instructions, not the schema itself.\n"
        "You must respond strictly as a JSON object that conforms to the provided "
        "PromptEvolutionResult schema (with fields new_prompt and rationale)."
    )
    user_prompt = (
        "Here is the current Schemaon system prompt to mutate:\n\n"
        f"CURRENT_PROMPT:\n{prompt}\n\n"
        "Produce a single mutated prompt that would be a good replacement for this Schemaon."
    )

    client = OpenAIJSONClient()
    try:
        result = client.complete_json(schema=schema, prompt=user_prompt, system_prompt=system_prompt)
        new_prompt = result.get("new_prompt")
        if isinstance(new_prompt, str) and new_prompt.strip():
            return new_prompt.strip()
    except LLMBackendError:
        # Fall back to deterministic mutation below.
        pass

    return _mutate_prompt_deterministic(prompt, max_snippets=max_snippets)


def _mutate_prompt_deterministic(prompt: str, *, max_snippets: int = 1) -> str:
    """Simple local mutation without LLM calls (fallback path)."""

    prompt = prompt.strip()
    if not prompt:
        return prompt

    sentences = [s.strip() for s in prompt.replace("\n", " ").split(".") if s.strip()]

    if len(sentences) > 1 and random.random() < 0.25:
        sentences = sentences[:-1]

    k = random.randint(0, max_snippets)
    if k > 0:
        snippets = random.sample(_MUTATION_SNIPPETS, k=min(k, len(_MUTATION_SNIPPETS)))
        sentences.extend(snippets)

    mutated = ". ".join(sentences)
    if mutated and not mutated.endswith("."):
        mutated += "."
    return mutated


def crossover_prompts(p1: str, p2: str) -> str:
    """Combine two prompts via LLM-guided crossover, with deterministic fallback."""

    p1 = (p1 or "").strip()
    p2 = (p2 or "").strip()
    if not p1 and not p2:
        return ""
    if not p1:
        return p2
    if not p2:
        return p1

    try:
        schema_path = ROOT / "schemas" / "biomimicry" / "prompt_evolution.schema.json"
        with schema_path.open("r", encoding="utf-8") as f:
            schema = json.load(f)
    except Exception:
        return _crossover_prompts_deterministic(p1, p2)

    system_prompt = (
        "You are evolving system prompts for biomimetic CorticalColumn agents.\n"
        "Given two existing column prompts, synthesize a new prompt that:\n"
        "- Inherits the best behaviors and roles from both parents.\n"
        "- Avoids redundancy and conflicting instructions.\n"
        "- Remains under 1024 characters.\n"
        "You must respond strictly as a JSON object that conforms to the provided "
        "PromptEvolutionResult schema (with fields new_prompt and rationale)."
    )
    user_prompt = (
        "Here are two parent column system prompts:\n\n"
        f"PARENT_1:\n{p1}\n\n"
        f"PARENT_2:\n{p2}\n\n"
        "Produce a single child prompt that could replace one of these columns."
    )

    client = OpenAIJSONClient()
    try:
        result = client.complete_json(schema=schema, prompt=user_prompt, system_prompt=system_prompt)
        new_prompt = result.get("new_prompt")
        if isinstance(new_prompt, str) and new_prompt.strip():
            return new_prompt.strip()
    except LLMBackendError:
        pass

    return _crossover_prompts_deterministic(p1, p2)


def _crossover_prompts_deterministic(p1: str, p2: str) -> str:
    """Deterministic sentence-level crossover (fallback path)."""

    p1 = (p1 or "").strip()
    p2 = (p2 or "").strip()
    if not p1 and not p2:
        return ""
    if not p1:
        return p2
    if not p2:
        return p1

    def _split_sentences(text: str) -> List[str]:
        return [s.strip() for s in text.replace("\n", " ").split(".") if s.strip()]

    s1 = _split_sentences(p1)
    s2 = _split_sentences(p2)
    if not s1 or not s2:
        return p1 if len(p1) >= len(p2) else p2

    cut1 = random.randint(1, len(s1))  # prefix length from p1
    cut2 = random.randint(0, len(s2) - 1)  # suffix start from p2

    combined = s1[:cut1] + s2[cut2:]
    child = ". ".join(combined)
    if child and not child.endswith("."):
        child += "."
    return child


__all__ = [
    "TaskTypeStats",
    "TournamentResult",
    "ColumnStats",
    "EvolutionStats",
    "run_tournament",
    "rank_columns_by_fitness",
    "select_columns_for_evolution",
    "mutate_prompt",
    "crossover_prompts",
]

