## Architecture Overview

Automator is a schema-driven, planner–executor system with autonomous agents that can improve workflows and add new actions.

### Components
- IR Schema (`schemas/ir.v1.json`): Defines `kind=process`, `version`, `metadata` (incl. `principal` RBAC, `termination`, optional `entryNodes`) and `nodes`.
- Registry (`registry/*.json`): Declares actions by plugin/action/version with input/output JSON Schemas and metadata.
- Runner (`runner.py`): Executes IR deterministically, supports `$ref` bindings to prior node outputs, per-node timeouts, dry-run stubs, and dynamic action handler loading.
- Validator (`tools/validator.py`): Validates IR against schema and action input schemas; checks DAG, reachability, termination bounds.
- Planner (`planner.py`): Interactive Ollama-backed Q&A to draft goal specs and workflows.
- Refiner (`tools/aider_refine.py`): Iteratively edits workflow (and associated code) using Aider until validate/dry-run/run/check pass.
- Compliance Checker (`tools/check.py`): Enforces goal specifications (required actions, artifacts, JSON invariants).
- Agents:
  - Schema Agent (`tools/schema_agent.py`): Produces input/output schemas from natural language (JSON only).
  - Implementers (`tools/implement_action_with_aider.py`, `tools/implement_action_with_cursor.py`): Generate/edit Python handlers and test workflows.
  - Auto Synthesizer (`tools/auto_synth_action.py`): Orchestrates schema synthesis + implementation from backlog or description.
- Backlog (`backlog/actions.jsonl`): Append-only action proposals discovered during refine.

### Data Flow
1. User (or dialog planner) describes a workflow goal.
2. Planner drafts IR, `refine` hardens to validation/compliance.
3. Unknown actions → appended to backlog; autosynth creates registry+handler+tests and re-integrates.
4. Runner executes workflows; events/logs live under `automator/runs/`.

### Reliability & Safety
- Dry-run mode synthesizes realistic outputs to catch graph/shape issues early.
- Timeouts and per-action stubs avoid hanging.
- RBAC via `metadata.principal`; `requiredPermissions` on actions.
- HITL/approvals: hooks present for pausing before risky nodes (extensible).

### Dynamic Action Loading
- Python handlers are auto-loaded from `automator/actions/*.py` exposing:
  ```python
  ACTIONS = {"plugin.transform.slugify": handler, ...}
  ```
- External handlers override built-ins if names collide.
