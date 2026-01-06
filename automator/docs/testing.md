## Testing & QA

### Validator
- `automator/tools/validator.py` – IR schema validation, DAG checks, input schema validation (per action).

### Self-Test
- `./automator/automator selftest` – Builds and validates a smoke workflow covering core actions (HTTP→XML→xml2json→write, HTTP POST).

### Examples Test
- `./automator/automator test-examples` – Validates and dry-runs all workflows in `automator/examples/`.
  - Skips non-workflow files (specs/artifacts) by introspecting `kind=process` & `nodes` presence.

### Analyze
- `./automator/automator analyze` – Summarize latest run events (metrics, durations, bytes written).

### CI ideas
- Add a CI job to run `test-examples` and `selftest` on PRs.
- Gate autosynth additions by a quick validate/dry-run pass.
