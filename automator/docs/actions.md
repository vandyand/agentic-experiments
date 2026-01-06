## Actions

Actions are declared in the registry (`automator/registry/*.json`) and implemented in Python handlers (`automator/actions/*.py`).

### Registry Entry
```json
{
  "kind": "plugin",
  "name": "plugin.transform",
  "versions": {
    "slugify": {
      "v1": {
        "title": "Transform text into a URL-safe slug",
        "requiredPermissions": [],
        "inputSchema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}, "additionalProperties": false},
        "outputSchema": {"type": "object", "required": ["slug"], "properties": {"slug": {"type": "string"}}, "additionalProperties": false}
      }
    }
  }
}
```

### Handler File
Each handler module must export a mapping:
```python
ACTIONS = {
  "plugin.transform.slugify": handler,
}
```
Handler signature: `handler(node: dict, resolved_input: dict) -> dict`, return shape must satisfy `outputSchema`.

### Dynamic Loading
- Runner auto-imports `automator/actions/*.py` on each run; external handlers override built-ins.

### New Action Pipeline (Autonomous)
- Unknown actions found during `refine` are appended to `backlog/actions.jsonl`.
- `auto-synth-action` orchestrates:
  1) Schema synthesis (`schema-agent`) → `inputSchema`/`outputSchema` JSON
  2) Implementation (`implement-action` via Aider or `implement-action-cursor` via Cursor Agent)
     - Implements handler file
     - Generates a minimal test workflow, fills inputs, binds output field
     - Validates and dry-runs; retries with constraints (XYZ protocol)
  3) Logs under `runs/autosynth_<id>/`

### Robustness (XYZ Protocol)
- File targeting: only the handler (and test workflow) are editable.
- Schema-anchored: output must match registry `outputSchema`.
- Determinism: standard library only; raise on invalid input.
- Iterative checks: validate → dry-run loop.
- Timeouts + logs: bounded calls, verbose logs in `runs/`.

### Backlog Management
- JSONL file: `automator/backlog/actions.jsonl`; each line is a JSON object with `id`, `plugin`, `action`, `version`, `rationale`, `status`.
- Commands:
```bash
./automator/automator backlog-actions list --status queued
./automator/automator backlog-actions implement-all
```

### Example: End-to-End Autosynth
```bash
./automator/automator backlog-actions add plugin.transform strip_html --rationale "Strip HTML tags from text"
./automator/automator auto-synth-action --from-backlog --engine aider --max-iters 3
```
