## Dev setup

- Use a single virtual environment at repo root:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

- External tools (not in requirements.txt):
  - jq (Ubuntu/Debian): `sudo apt-get install -y jq`
  - aider CLI (pipx or pip) for LLM-backed tools (`implement-action`, `schema-agent`, `refine`, `llm.complete`)
  - Set `OPENROUTER_API_KEY` (or `OPENAI_API_KEY`) in your shell rc so LLM calls work

## Common commands

```bash
# validate / dry-run / run
.venv/bin/python automator/automator validate automator/examples/arxiv-search.yaml
.venv/bin/python automator/automator dry-run automator/examples/arxiv-search.yaml
.venv/bin/python automator/automator run automator/examples/arxiv-search.yaml

# test all examples
.venv/bin/python automator/automator test-examples

# plan interactively (ollama optional)
.venv/bin/python automator/automator plan --interactive --out-ir automator/runs/plan.yaml --format yaml

# refine a workflow (requires aider + API key)
.venv/bin/python automator/automator refine automator/examples/arxiv-search.yaml --goal-doc .automator/goals/latest.md --spec automator/examples/arxiv-search.spec.json

# autosynthesize actions from backlog (requires aider + API key)
.venv/bin/python automator/automator auto-synth-action --from-backlog --engine aider

# propose next items
.venv/bin/python automator/automator roadmapper --top-actions 5 --top-workflows 3

# synthesize a workflow from a goal
.venv/bin/python automator/automator workflow-synthesizer --goal "wikipedia summary"
```

## Notes
- Runner now supports JSONPath `$ref` and validates outputs at runtime against registry schemas.
- HTTP actions return `{status, body, json?}` where `body` is parsed JSON when possible.
- jq and llm handlers are implemented; jq uses system `jq` binary; llm uses aider under the hood.
- Event logs live under `automator/runs/.../events.jsonl`.

## Knowledge stack configuration

- High-level architecture and phased plan live in `docs/multi-agent-kb-roadmap.md`.
- KB-related configuration is kept under `config/`:
  - `config/kb.example.yaml`: example config for Memgraph, vector stores, and formal KB (OpenCyc/KBpedia slice).
  - Copy to `config/kb.yaml` and adjust for your local setup.
- Environment variable conventions (used by future KB code):
  - `MEMGRAPH_URI`, `MEMGRAPH_USERNAME`, `MEMGRAPH_PASSWORD`
  - `VECTOR_BACKEND`, `VECTOR_GLOBAL_PATH`, `VECTOR_PER_AGENT_PATH`
  - `FORMAL_KB_PATH`

