# Automator – Schema-Driven LLM Workflow Engine

Automator is a schema-first, locally runnable workflow automation engine that plans, validates, dry-runs, executes, and continuously improves workflows using LLM-based agents. It emphasizes reliability, safety, and developer ergonomics.

This README orients new contributors in minutes. For deeper details, see docs/.

## Key Concepts
- IR (Intermediate Representation): Minimal DAG schema for workflows (`kind=process`, `nodes`, `metadata`).
- Actions: Typed operations (e.g., `plugin.http.get`, `plugin.files.write`). Contracts are defined in registry JSON files; Python handlers implement runtime logic.
- Runner: Deterministic engine executing IR with `$ref` data binding, retries, timeouts, RBAC, HITL hooks, and rich dry-run stubs.
- Agents: Specialized tools that plan, refine, synthesize schemas, and implement actions (via Aider or Cursor Agent).
- Compliance: Goal specs define expected actions/artifacts/invariants; `check` enforces compliance.

## Quick Start

Prereqs: Python 3.12+, `aider` CLI, optional `cursor-agent` (headless), OpenRouter API key for free model.

```bash
# Validate, dry-run, run a workflow
./automator/automator validate automator/examples/arxiv-search.yaml
./automator/automator dry-run automator/examples/arxiv-search.yaml
./automator/automator run automator/examples/arxiv-search.yaml

# Check compliance against a goal spec
./automator/automator check automator/examples/arxiv-search.yaml --spec automator/examples/arxiv-search.spec.json

# Plan interactively (Ollama local model) and write a workflow
./automator/automator plan --interactive --out-ir automator/runs/plan.yaml --format yaml

# Refine a workflow until it validates, runs, and complies
./automator/automator refine automator/examples/arxiv-search.yaml --goal-doc .automator/goals/latest.md --spec automator/examples/arxiv-search.spec.json

# Validate & dry-run ALL examples at once
./automator/automator test-examples
```

## Autonomous Action Synthesis (Hands-Off)

Unknown actions discovered during `refine` are appended to the backlog and can be fully synthesized (schemas + Python handler + test workflow) automatically.

```bash
# Queue an idea (also happens automatically via refine when unknown actions are seen)
./automator/automator backlog-actions add plugin.transform slugify --rationale "Turn text into URL-safe slug"

# Process all queued items end-to-end (uses free OpenRouter model)
./automator/automator auto-synth-action --from-backlog --engine aider --max-iters 3
# or use Cursor Agent as the engine
./automator/automator auto-synth-action --from-backlog --engine cursor
```

Logs and artifacts: `automator/runs/autosynth_<id>/`.

## Core CLI

- `validate`: Schema and structural validation of a workflow
- `dry-run`: Deterministic simulation with synthesized outputs
- `run`: Execute real steps
- `analyze`: Analyze latest run events (metrics)
- `plan`: Planner (interactive via local Ollama)
- `refine`: Iterative fixer using Aider to reach compliance
- `check`: Compliance against goal spec
- `selftest`: Smoke test of core actions
- `test-examples`: Validate & dry-run all example workflows
- `new-action`: Scaffold registry + handler stub
- `backlog-actions`: List/add/implement backlog items
- `schema-agent`: Generate input/output schemas from NL description
- `implement-action`: Implement action with Aider and robustness loop
- `implement-action-cursor`: Implement action via Cursor Agent (headless)
- `auto-synth-action`: Fully automated (schemas + implementation) from backlog or description

## Developer Onboarding
Read these next, in order:
1. docs/architecture.md – Big picture and data flow
2. docs/workflows.md – IR schema, examples, `$ref` bindings
3. docs/actions.md – Registry, handlers, dynamic loading, synthesis pipeline
4. docs/refine.md – Validation → dry-run → run → compliance loop
5. docs/agents.md – Schema agent, implementers (Aider/Cursor), Reliability Manager
6. docs/testing.md – Self-test, examples test, analyze
7. docs/operations.md – Keys, models, timeouts, costs
8. docs/backlog.md – Backlog JSONL and commands
9. docs/security.md – RBAC, HITL, guarding

Contributions welcome. Open a PR with targeted changes; include validate/dry-run steps and short logs/snippets.
