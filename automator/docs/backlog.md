## Backlog: Action Proposals

### File
- `automator/backlog/actions.jsonl` – Append-only JSON Lines file.
- Each line is a JSON object: `{id, plugin, action, version, title, rationale, status, proposedBy, createdAt, inputSchema?, outputSchema?}`.

### Sources
- `refine` enqueues unknown actions automatically (status=queued).
- Users can enqueue manually:

```bash
./automator/automator backlog-actions add plugin.transform slugify --rationale "Turn text into URL-safe slug"
```

### Processing
- Fully automated:

```bash
./automator/automator auto-synth-action --from-backlog --engine aider --max-iters 3
# or
./automator/automator auto-synth-action --from-backlog --engine cursor
```

### Management
- List/filter:
```bash
./automator/automator backlog-actions list --status queued
```
- Scaffold-only (no schema gen):
```bash
./automator/automator backlog-actions implement-all
```
