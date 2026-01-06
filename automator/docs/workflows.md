## Workflows (IR)

### Shape
- `kind: process`, `version: "1"`
- `metadata`:
  - `name`, `createdAt`, `risk`
  - `principal`: `{id, permissions[]}`
  - `termination`: `{maxNodes, maxRuntimeMs, warnAtPct}`
  - optional `entryNodes: [id]`
- `nodes: [ { id, actionRef, schemaVersion, dependsOn[], input{}, timeoutMs, retry{} } ]`

### Data Binding
- `$ref` resolves JSON paths into prior outputs:
  - Supported: `$.nodes.<nodeId>.output.<field>[.<subfield>...]`
- Strings may contain `$ref` placeholders; runner resolves to strings/objects.

### Common Actions
- `plugin.http.get/post`: `{url, params/json, headers}` → `{body}` (string)
- `plugin.files.write`: `{path, content, overwrite?}` → `{bytesWritten}`
- `plugin.transform.jq`: `{data, expression}` → `{result}` (dry-run passthrough)
- `plugin.transform.xml2json`: `{xml}` → `{json}` (string)
- `plugin.llm.complete`: `{model, prompt, ...}` → `{text}` (dry-run synthetic)
- `plugin.core.echo`: flexible echo of inputs

### Examples
See `automator/examples/`. Batch test:

```bash
./automator/automator test-examples
```

### Validation & Checks
- `validate` performs IR schema checks, DAG reachability, action input schema validation.
- `check` enforces goal specs:
  - `requiredActions`: e.g., `plugin.http.get`
  - `expectedArtifacts`: `path` must exist with `minSizeBytes`
  - `jsonInvariants`: JSONPath-based assertions on artifacts
