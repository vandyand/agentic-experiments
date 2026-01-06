## Security & Safety

### RBAC
- Workflows include `metadata.principal` with `permissions`.
- Actions declare `requiredPermissions`; runner can enforce before execution.

### HITL
- Approval gates for risky operations (e.g., `http.post`, external side effects) – integrate with file-based or UI approvals.

### Dry-Run First
- Encourage `dry-run` to surface `$ref` issues, missing outputs, schema mismatches without side effects.

### Timeouts & Retries
- Use `timeoutMs` per node and `retry` policies for transient endpoints.

### Sandboxing
- Handlers are pure Python; avoid external processes in custom actions. Consider per-plugin sandboxes for untrusted code.

### Secrets
- `$secret` interpolation (if added) should read from secure env/keyring and never log raw values.
