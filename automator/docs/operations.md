## Operations

### Environment
- Python 3.12+
- `aider` CLI (for refine and implementer)
- Optional: `cursor-agent` (headless edits) – `--engine cursor`
- Optional: Ollama for planner `--interactive`

### Keys & Models
- Free model for schema + implementers: `openrouter/meta-llama/llama-3.3-70b-instruct:free`
- Export `OPENROUTER_API_KEY` (or `OPENAI_API_KEY`) before running autosynth/refine.

### Costs & Limits
- Prefer Aider + free OpenRouter model for low cost; switch to cursor-agent selectively for harder edits.
- Constrain `--max-iters`, timeouts; autosynth logs everything for audit.

### Logs & Artifacts
- Runs: `automator/runs/`
  - `refine_<ts>/iter_<n>/...`
  - `autosynth_<id>/...`
  - test workflows and output artifacts

### Troubleshooting
- `validate` fails: see `validate.out` under refine or run directly.
- `dry-run` fails: check `$ref` paths; ensure output field names exist.
- Unknown actions: see `backlog/actions.jsonl` and run autosynth.
