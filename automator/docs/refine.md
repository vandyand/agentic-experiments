## Refine: Make Workflows Compliant

`refine` uses Aider to iteratively edit workflows (and related files) until they validate, dry-run, run, and pass compliance checks.

### Stages per iteration
1) validate – IR/schema checks
2) dry-run – simulate; catch graph/shape issues early
3) run – real execution
4) check – enforce goal spec

If any step fails, refine constructs an instruction (with goal doc, spec, workflow, error tails) and calls Aider with whole-file editing.

### Guardrails
- Unknown actions pre-check: find `actionRef` not present in registry∩runner set; ask Aider to replace with allowed actions. Also **append** unknown actions to `backlog/actions.jsonl`.
- Action Catalog: inject allowed actions and input schema requirements into instruction.
- Auto-fixes before validate:
  - `plugin.transform.jq`: `script`→`expression`
  - `plugin.files.write`: `data`→`content`

### Logging
- Per-iteration artifacts under `automator/runs/refine_<ts>/iter_<n>/`:
  - `validate.out`, `dry_run.out`, `run.out`, `check.out`
  - `instruction.md`, `aider.out`, `aider.call.json`

### Best Practices
- Keep nodes small and typed; prefer HTTP→Transform→Write patterns
- Set `timeoutMs` per node; use `retry` for transient endpoints
- Ensure headers (e.g., `User-Agent`) for public APIs
