## Agents

### Planner (interactive)
- `planner.py --interactive` conducts a dialog via local Ollama, synthesizes a goal doc, and emits a starter workflow.

### Schema Agent
- `tools/schema_agent.py` – JSON-only agent that produces `inputSchema`/`outputSchema` from NL description.

### Implementers
- Aider-based (`tools/implement_action_with_aider.py`):
  - Implements handler and updates test workflow.
  - If schemas are empty/closed, relaxes registry schemas (adds sensible defaults).
  - Uses XYZ robustness protocol.
- Cursor-based (`tools/implement_action_with_cursor.py`):
  - Uses `cursor-agent --print` to author the handler, then validates a generated test workflow.

### Auto Synthesizer
- `tools/auto_synth_action.py` – Orchestrates schema synthesis + implementation from backlog or `--desc`.
- Engines: `--engine aider` (default) or `--engine cursor`.
- Logs: `runs/autosynth_<id>/`.

### Reliability Manager Primitive
- Strict file targeting
- Schema conformance checks
- Deterministic outputs; exceptions for invalid input
- Iterative validation/dry-run with bounded retries
- Verbose logs for diagnosis

These primitives are reused across agents (schema-gen, implementers, refine) to ensure high reliability.
