#!/usr/bin/env python3
import json, sys, os, time, hashlib, argparse, random, subprocess, re
from typing import Dict, Any, List, Tuple
try:
    import yaml  # optional YAML support
except Exception:
    yaml = None
try:
    from jsonpath_ng import parse as jsonpath_parse  # optional robust JSONPath
except Exception:
    jsonpath_parse = None

ROOT = os.path.dirname(__file__)
RUNS_DIR = os.path.join(ROOT, 'runs')
REGISTRY_DIR = os.path.join(ROOT, 'registry')

# Minimal schema validator (same as validator.py subset)

def validate_against_schema(data: Any, schema: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    t = schema.get("type")
    # Allow $ref placeholder for bindings
    if isinstance(data, dict) and set(data.keys()) == {"$ref"} and isinstance(data["$ref"], str):
        return errors
    if t == "object":
        if not isinstance(data, dict):
            errors.append(f"Expected object, got {type(data).__name__}")
            return errors
        required = schema.get("required", [])
        for key in required:
            if key not in data:
                errors.append(f"Missing required field '{key}'")
        props = schema.get("properties", {})
        for k, v in data.items():
            if k in props:
                errors.extend(validate_against_schema(v, props[k]))
        if schema.get("additionalProperties") is False:
            allowed = set(props.keys())
            extras = [k for k in data.keys() if k not in allowed]
            if extras:
                errors.append(f"Unexpected properties: {extras}")
    elif t == "string":
        if not isinstance(data, str):
            errors.append(f"Expected string, got {type(data).__name__}")
    elif t == "integer":
        if not isinstance(data, int):
            errors.append(f"Expected integer, got {type(data).__name__}")
    elif t == "boolean":
        if not isinstance(data, bool):
            errors.append(f"Expected boolean, got {type(data).__name__}")
    elif t == "array":
        if not isinstance(data, list):
            errors.append(f"Expected array, got {type(data).__name__}")
    return errors


def load_registry() -> Dict[str, Dict[str, Any]]:
    reg: Dict[str, Dict[str, Any]] = {}
    for fname in os.listdir(REGISTRY_DIR):
        if not fname.endswith('.json'):
            continue
        with open(os.path.join(REGISTRY_DIR, fname), 'r') as f:
            doc = json.load(f)
        name = doc.get('name')
        for action, vers in doc.get('versions', {}).items():
            for ver, meta in vers.items():
                reg[f"{name}.{action}:{ver}"] = meta
    return reg


def action_meta(registry: Dict[str, Dict[str, Any]], action_ref: str, schema_version: str) -> Dict[str, Any]:
    # actionRef like plugin.files.write
    parts = action_ref.split('.')
    plugin = '.'.join(parts[:2])
    action = parts[2]
    key = f"{plugin}.{action}:{schema_version}"
    if key not in registry:
        raise KeyError(f"Registry missing action {key}")
    return registry[key]


def load_ir(path: str) -> Dict[str, Any]:
    with open(path, 'r') as f:
        if path.endswith(('.yml', '.yaml')):
            if yaml is None:
                raise RuntimeError('YAML support not available. Install PyYAML or use JSON.')
            return yaml.safe_load(f)
        return json.load(f)


def build_outputs_map(context: Dict[str, Any]) -> Dict[str, Any]:
    return {"nodes": {nid: {"output": out} for nid, out in context.items()}}


def resolve_ref_path(path: str, outputs_map: Dict[str, Any]) -> Any:
    # Prefer robust library if available
    if jsonpath_parse is not None:
        expr = jsonpath_parse(path)
        matches = expr.find(outputs_map)
        if not matches:
            raise KeyError(f"JSONPath matched no values: {path}")
        return matches[0].value
    # Fallback minimal resolver for paths like $.nodes.NODEID.output.foo[0].bar
    if not path.startswith('$.'):
        raise KeyError(f"Invalid ref path: {path}")
    cursor: Any = outputs_map
    parts = path[2:].split('.')
    for part in parts:
        i = 0
        token = ''
        while i < len(part) and part[i] != '[':
            token += part[i]
            i += 1
        if token:
            if isinstance(cursor, dict) and token in cursor:
                cursor = cursor[token]
            else:
                raise KeyError(f"Path segment not found: {token}")
        while i < len(part):
            if part[i] != '[':
                raise KeyError(f"Malformed ref segment: {part}")
            j = part.find(']', i)
            if j == -1:
                raise KeyError(f"Unclosed bracket in: {part}")
            idx = int(part[i+1:j])
            if not isinstance(cursor, list):
                raise KeyError(f"Not an array at {part}")
            cursor = cursor[idx]
            i = j + 1
    return cursor


def resolve_input_bindings(value: Any, outputs_map: Dict[str, Any]) -> Any:
    if isinstance(value, dict):
        if set(value.keys()) == {"$ref"}:
            return resolve_ref_path(value["$ref"], outputs_map)
        if set(value.keys()) == {"$secret"}:
            return resolve_secret(value["$secret"])
        return {k: resolve_input_bindings(v, outputs_map) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_input_bindings(v, outputs_map) for v in value]
    if isinstance(value, str):
        # Interpolate inline {$ref: "..."} occurrences inside strings
        pattern = re.compile(r"\{\s*\$ref\s*:\s*\"([^\"]+)\"\s*\}")
        def repl(m):
            ref_path = m.group(1)
            resolved = resolve_ref_path(ref_path, outputs_map)
            return json.dumps(resolved)
        s = pattern.sub(repl, value)
        # Interpolate inline {$secret: "KEY"}
        sp = re.compile(r"\{\s*\$secret\s*:\s*\"([^\"]+)\"\s*\}")
        def srepl(m):
            key = m.group(1)
            val = resolve_secret(key)
            return str(val)
        return sp.sub(srepl, s)
    return value


def resolve_secret(key: str) -> str:
    env_key = 'AUTOMATOR_SECRET_' + re.sub('[^A-Z0-9_]', '_', key.upper())
    if env_key in os.environ:
        return os.environ[env_key]
    # file-based secrets: ~/.automator/secrets/<key> or automator/secrets/<key>
    home_path = os.path.expanduser(f"~/.automator/secrets/{key}")
    repo_path = os.path.join(os.path.dirname(__file__), 'secrets', key)
    for p in (home_path, repo_path):
        if os.path.exists(p):
            with open(p, 'r') as f:
                return f.read().strip()
    raise KeyError(f"Secret not found: {key}")


def event_writer(run_dir: str):
    path = os.path.join(run_dir, 'events.jsonl')
    f = open(path, 'a', buffering=1)
    def write(evt: Dict[str, Any]):
        f.write(json.dumps(evt) + "\n")
        f.flush()
    return write


def idempotency_key(node_id: str, schema_version: str, input_obj: Dict[str, Any], run_id: str) -> str:
    h = hashlib.sha256()
    h.update(node_id.encode())
    h.update(schema_version.encode())
    h.update(json.dumps(input_obj, sort_keys=True).encode())
    h.update(run_id.encode())
    return h.hexdigest()


class RetryableError(Exception):
    pass


class PermanentError(Exception):
    pass


def exec_node(node: Dict[str, Any], reg: Dict[str, Dict[str, Any]], context: Dict[str, Any], write_evt, run_id: str, principal_perms: List[str], dry_run: bool) -> Dict[str, Any]:
    meta = action_meta(reg, node['actionRef'], node['schemaVersion'])
    required_perms = meta.get('requiredPermissions', [])
    if any(p not in principal_perms for p in required_perms):
        raise PermissionError(f"Missing required permissions {required_perms} for node {node['id']}")

    # Approval gate
    approval = node.get('approval') or {}
    if approval.get('required'):
        approvals_dir = os.path.join(RUNS_DIR, run_id, 'approvals')
        os.makedirs(approvals_dir, exist_ok=True)
        pending_path = os.path.join(approvals_dir, f"{node['id']}.pending")
        approved_path = os.path.join(approvals_dir, f"{node['id']}.approved")
        # Emit request event and create pending marker
        evt = {"type": "approval_requested", "nodeId": node['id'], "role": approval.get('role'), "ts": int(time.time())}
        write_evt(evt)
        if not os.path.exists(pending_path) and not os.path.exists(approved_path):
            with open(pending_path, 'w') as f:
                json.dump({"runId": run_id, "nodeId": node['id'], "ts": int(time.time())}, f)
        if not os.path.exists(approved_path):
            print(f"APPROVAL_PENDING: approve by creating {approved_path} (optionally with approver JSON)")
            sys.exit(11)
        else:
            write_evt({"type": "approval_granted", "nodeId": node['id'], "ts": int(time.time())})

    # Idempotency store (filesystem-based PoC) with TTL pruning
    idem_dir = os.path.join(RUNS_DIR, 'idem')
    os.makedirs(idem_dir, exist_ok=True)
    # prune expired entries
    now = int(time.time())
    for fname in os.listdir(idem_dir):
        if not fname.endswith('.json'):
            continue
        try:
            with open(os.path.join(idem_dir, fname), 'r') as f:
                doc = json.load(f)
            if doc.get('expires', 0) < now:
                os.remove(os.path.join(idem_dir, fname))
        except Exception:
            pass

    # Resolve bindings
    resolved_input = resolve_input_bindings(node['input'], build_outputs_map(context))

    # Idempotency cache lookup based on effective input
    key = idempotency_key(node['id'], node['schemaVersion'], resolved_input, run_id)
    key_path = os.path.join(idem_dir, key + '.json')
    if not dry_run and os.path.exists(key_path):
        with open(key_path, 'r') as f:
            cached_doc = json.load(f)
        cached = cached_doc.get('output', cached_doc)
        write_evt({"type": "node_cached", "nodeId": node['id'], "ts": int(time.time())})
        return cached

    # Execute supported actions
    def perform_action() -> Dict[str, Any]:
        if node['actionRef'] == 'plugin.core.echo':
            return resolved_input
        elif node['actionRef'] == 'plugin.files.write':
            in_schema = meta.get('inputSchema', {"type": "object"})
            errs = validate_against_schema(resolved_input, in_schema)
            if errs:
                raise PermanentError(f"Input schema error: {errs}")
            path = resolved_input['path']
            content = resolved_input['content']
            overwrite = resolved_input.get('overwrite', False)
            if dry_run:
                return {"bytesWritten": len(str(content).encode())}
            if os.path.exists(path) and not overwrite:
                raise PermanentError(f"File exists and overwrite=false: {path}")
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            with open(path, 'w') as f:
                f.write(content)
            return {"bytesWritten": len(content.encode())}
        elif node['actionRef'] == 'plugin.http.get':
            # HTTP GET with requests if available, else urllib
            timeout_sec = max(1, int((node.get('timeoutMs') or 10000) / 1000))
            url = resolved_input['url']
            params = resolved_input.get('params') or {}
            headers = resolved_input.get('headers') or {}
            if dry_run:
                # Synthesize outputs tailored to common endpoints for reliable $ref downstream
                if isinstance(url, str) and 'wikipedia.org' in url:
                    if '/w/api.php' in url:
                        # Wikipedia search API-like shape
                        return {
                            "status": 200,
                            "body": {
                                "query": {
                                    "search": [
                                        {"title": "Sample Article One"},
                                        {"title": "Sample Article Two"},
                                        {"title": "Sample Article Three"}
                                    ]
                                }
                            }
                        }
                    if '/api/rest_v1/page/plain/' in url:
                        # Wikipedia REST page plain text
                        return {"status": 200, "body": "Sample Wikipedia article content for dry-run."}
                    if '/api/rest_v1/page/summary/' in url:
                        # Wikipedia REST page summary JSON
                        return {"status": 200, "body": {"title": "Sample Article", "extract": "Sample extract for dry-run."}}
                # Default generic sample for other APIs
                return {"status": 200, "body": [{"number": 1, "title": "Sample issue title", "created_at": "2025-11-01T00:00:00Z"}]}
            try:
                try:
                    import requests  # type: ignore
                    resp = requests.get(url, params=params, headers=headers, timeout=timeout_sec)
                    status = resp.status_code
                    if status >= 500 or status == 429:
                        raise RetryableError(f"HTTP {status}")
                    if status >= 400:
                        raise PermanentError(f"HTTP {status}")
                    try:
                        body = resp.json()
                    except Exception:
                        raise PermanentError("Response is not JSON")
                except ImportError:
                    from urllib.parse import urlencode
                    from urllib.request import Request, urlopen
                    full_url = url
                    if params:
                        qs = urlencode(params)
                        sep = '&' if ('?' in url) else '?'
                        full_url = f"{url}{sep}{qs}"
                    req = Request(full_url, headers=headers, method='GET')
                    with urlopen(req, timeout=timeout_sec) as r:  # nosec - controlled URL for PoC
                        status = getattr(r, 'status', 200)
                        if status >= 500 or status == 429:
                            raise RetryableError(f"HTTP {status}")
                        if status >= 400:
                            raise PermanentError(f"HTTP {status}")
                        data = r.read()
                        try:
                            body = json.loads(data)
                        except Exception:
                            raise PermanentError("Response is not JSON")
                return {"status": status, "body": body}
            except RetryableError:
                raise
            except PermanentError:
                raise
            except Exception as e:
                # Network errors -> retryable
                raise RetryableError(str(e))
        elif node['actionRef'] == 'plugin.http.get':
            # HTTP GET with requests if available, else urllib
            timeout_sec = max(1, int((node.get('timeoutMs') or 10000) / 1000))
            url = resolved_input['url']
            params = resolved_input.get('params') or {}
            headers = resolved_input.get('headers') or {}
            if dry_run:
                # Synthesize outputs tailored to common endpoints for reliable $ref downstream
                if isinstance(url, str) and 'arxiv.org' in url:
                    return {
                        "status": 200,
                        "body": {
                            "title": "Sample Article",
                            "authors": ["Author1", "Author2"],
                            "published": "2025-11-01T00:00:00Z"
                        }
                    }
                # Default generic sample for other APIs
                return {"status": 200, "body": [{"number": 1, "title": "Sample issue title", "created_at": "2025-11-01T00:00:00Z"}]}
            try:
                try:
                    import requests  # type: ignore
                    resp = requests.get(url, params=params, headers=headers, timeout=timeout_sec)
                    status = resp.status_code
                    if status >= 500 or status == 429:
                        raise RetryableError(f"HTTP {status}")
                    if status >= 400:
                        raise PermanentError(f"HTTP {status}")
                    try:
                        body = resp.json()
                    except Exception:
                        raise PermanentError("Response is not JSON")
                except ImportError:
                    from urllib.parse import urlencode
                    from urllib.request import Request, urlopen
                    full_url = url
                    if params:
                        qs = urlencode(params)
                        sep = '&' if ('?' in url) else '?'
                        full_url = f"{url}{sep}{qs}"
                    req = Request(full_url, headers=headers, method='GET')
                    with urlopen(req, timeout=timeout_sec) as r:  # nosec - controlled URL for PoC
                        status = getattr(r, 'status', 200)
                        if status >= 500 or status == 429:
                            raise RetryableError(f"HTTP {status}")
                        if status >= 400:
                            raise PermanentError(f"HTTP {status}")
                        data = r.read()
                        try:
                            body = json.loads(data)
                        except Exception:
                            raise PermanentError("Response is not JSON")
                return {"status": status, "body": body}
            except RetryableError:
                raise
            except PermanentError:
                raise
            except Exception as e:
                # Network errors -> retryable
                raise RetryableError(str(e))
        elif node['actionRef'] == 'plugin.transform.jq':
            # Apply jq expression to input data using system jq
            expr = resolved_input['expression']
            data = resolved_input['data']
            timeout_sec = max(1, int((node.get('timeoutMs') or 5000) / 1000))
            if dry_run:
                return {"result": data}
            try:
                proc = subprocess.run(
                    ['jq', '-c', expr],
                    input=json.dumps(data),
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec
                )
            except FileNotFoundError:
                # Fallback for known simple patterns
                if expr.strip() == "[.[] | {number, title, created_at}]":
                    if isinstance(data, list):
                        result = [
                            {
                                "number": item.get("number"),
                                "title": item.get("title"),
                                "created_at": item.get("created_at")
                            }
                            for item in data if isinstance(item, dict)
                        ]
                        return {"result": result}
                raise PermanentError("jq not installed")
            except subprocess.TimeoutExpired:
                raise RetryableError("jq timeout")
            if proc.returncode != 0:
                raise PermanentError(f"jq error: {proc.stderr.strip()}")
            try:
                result = json.loads(proc.stdout.strip() or 'null')
            except Exception:
                raise PermanentError("jq output not JSON")
            return {"result": result}
        elif node['actionRef'] == 'plugin.http.post':
            timeout_sec = max(1, int((node.get('timeoutMs') or 10000) / 1000))
            url = resolved_input['url']
            body = resolved_input.get('body') or {}
            headers = resolved_input.get('headers') or {}
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'
            if dry_run:
                return {"status": 201, "body": {"ok": True}}
            try:
                try:
                    import requests  # type: ignore
                    resp = requests.post(url, json=body, headers=headers, timeout=timeout_sec)
                    status = resp.status_code
                    if status >= 500 or status == 429:
                        raise RetryableError(f"HTTP {status}")
                    if status >= 400:
                        raise PermanentError(f"HTTP {status}")
                    try:
                        resp_body = resp.json()
                    except Exception:
                        resp_body = resp.text
                except ImportError:
                    from urllib.request import Request, urlopen
                    data = json.dumps(body).encode()
                    req = Request(url, data=data, headers=headers, method='POST')
                    with urlopen(req, timeout=timeout_sec) as r:  # nosec - controlled URL
                        status = getattr(r, 'status', 200)
                        if status >= 500 or status == 429:
                            raise RetryableError(f"HTTP {status}")
                        if status >= 400:
                            raise PermanentError(f"HTTP {status}")
                        data = r.read()
                        try:
                            resp_body = json.loads(data)
                        except Exception:
                            resp_body = data.decode(errors='ignore')
                return {"status": status, "body": resp_body}
            except RetryableError:
                raise
            except PermanentError:
                raise
            except Exception as e:
                raise RetryableError(str(e))
        elif node['actionRef'] == 'plugin.llm.complete':
            model = resolved_input['model']
            prompt = resolved_input['prompt']
            timeout_sec = max(5, int((node.get('timeoutMs') or 30000) / 1000))
            if dry_run:
                return {"text": "[dry-run] summary"}
            try:
                proc = subprocess.run(
                    ['ollama', 'run', model, prompt],
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec
                )
            except subprocess.TimeoutExpired:
                raise RetryableError("ollama timeout")
            if proc.returncode != 0:
                raise RetryableError(f"ollama failed: {proc.stderr.strip()}")
            text = (proc.stdout or '').strip()
            if not text:
                raise RetryableError("ollama empty output")
            return {"text": text}
        else:
            raise PermanentError(f"Unsupported actionRef {node['actionRef']}")

    # Retry loop with jittered exponential backoff
    max_attempts = int((node.get('retry') or {}).get('maxAttempts', 1))
    base_backoff = int((node.get('retry') or {}).get('backoffMs', 0))
    attempt = 0
    while True:
        attempt += 1
        try:
            output = perform_action()
            break
        except PermanentError as e:
            # Do not retry
            raise
        except Exception as e:
            if attempt >= max_attempts:
                raise
            # schedule retry event
            factor = 2 ** (attempt - 1)
            jitter = random.uniform(0.8, 1.2)
            backoff_ms = int(base_backoff * factor * jitter)
            write_evt({
                "type": "node_retry_scheduled",
                "nodeId": node['id'],
                "attempt": attempt,
                "backoff_ms": backoff_ms,
                "error": str(e),
                "ts": int(time.time())
            })
            time.sleep(backoff_ms / 1000.0)

    out_schema = meta.get('outputSchema', {"type": "object"})
    oerrs = validate_against_schema(output, out_schema)
    if oerrs:
        # Drift detection event
        write_evt({"type": "schema_drift_detected", "nodeId": node['id'], "errors": oerrs, "sample": output, "ts": int(time.time())})
        drift = meta.get('drift', {})
        if drift.get('strictMode'):
            raise ValueError(f"Output violated schema: {oerrs}")

    if not dry_run:
        with open(key_path, 'w') as f:
            json.dump({"output": output, "expires": now + 86400}, f)
    return output


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ir', help='Path to IR (json or yaml)')
    ap.add_argument('--dry-run', action='store_true', help='Resolve and validate, skip execution')
    ap.add_argument('--validate-only', action='store_true', help='Alias of --dry-run')
    args = ap.parse_args()
    if args.validate_only:
        args.dry_run = True
    ir = load_ir(args.ir)

    run_id = str(int(time.time()))
    run_dir = os.path.join(RUNS_DIR, run_id)
    os.makedirs(run_dir, exist_ok=True)
    write_evt = event_writer(run_dir)

    write_evt({"type": "process_started", "runId": run_id, "ts": int(time.time())})

    nodes = ir['nodes']
    id_to_node = {n['id']: n for n in nodes}
    # Simple topo order (assuming previously validated DAG)
    indeg = {n['id']: 0 for n in nodes}
    for n in nodes:
        for d in n.get('dependsOn') or []:
            indeg[n['id']] += 1
    q = [nid for nid, deg in indeg.items() if deg == 0]
    order = []
    while q:
        cur = q.pop(0)
        order.append(cur)
        for n in nodes:
            if cur in (n.get('dependsOn') or []):
                indeg[n['id']] -= 1
                if indeg[n['id']] == 0:
                    q.append(n['id'])

    registry = load_registry()
    context: Dict[str, Any] = {}

    # Principal permissions: use metadata.principal.permissions if present, else fallback by risk
    meta = ir['metadata']
    principal_perms = meta.get('principal', {}).get('permissions') or (["write:fs"] if meta['risk'] in ("low", "medium") else [])

    # Termination guard with warning
    term = ir['metadata']['termination']
    warn_pct = term.get('warnAtPct', 90)
    max_runtime = term['maxRuntimeMs'] / 1000.0
    start_ts = time.time()

    succeeded = 0
    failed = 0
    retries_total = 0
    for i, nid in enumerate(order, 1):
        elapsed = time.time() - start_ts
        if elapsed > (warn_pct / 100.0) * max_runtime:
            write_evt({"type": "termination_warning", "elapsedSec": elapsed, "ts": int(time.time())})
        if elapsed > max_runtime:
            write_evt({"type": "process_terminated", "reason": "timeout", "elapsedSec": elapsed, "ts": int(time.time())})
            print('TIMEOUT')
            sys.exit(10)

        node = id_to_node[nid]
        node_start = time.time()
        write_evt({"type": "node_started", "nodeId": nid, "ts": int(node_start)})
        try:
            out = exec_node(node, registry, context, write_evt, run_id, principal_perms, args.dry_run)
            context[nid] = out
            end = time.time()
            # Per-node timeout check
            node_timeout_ms = (node.get('timeoutMs') or 0)
            if node_timeout_ms:
                dur_ms = int((end - node_start) * 1000)
                warn_thresh = int(0.8 * node_timeout_ms)
                if dur_ms >= warn_thresh and dur_ms < node_timeout_ms:
                    write_evt({"type": "node_timeout_warning", "nodeId": nid, "duration_ms": dur_ms, "timeout_ms": node_timeout_ms, "ts": int(end)})
                if dur_ms > node_timeout_ms:
                    raise TimeoutError(f"Node {nid} exceeded timeout {node_timeout_ms}ms with duration {dur_ms}ms")
            write_evt({
                "type": "node_succeeded",
                "nodeId": nid,
                "output": out,
                "duration_ms": int((end - node_start) * 1000),
                "output_size_bytes": len(json.dumps(out).encode()),
                "ts": int(end)
            })
            succeeded += 1
        except SystemExit:
            raise
        except Exception as e:
            end = time.time()
            write_evt({"type": "node_failed", "nodeId": nid, "error": str(e), "duration_ms": int((end - node_start) * 1000), "ts": int(end)})
            print(f"NODE_FAILED: {nid}: {e}")
            failed += 1
            sys.exit(9)

    total_end = time.time()
    write_evt({
        "type": "process_succeeded",
        "runId": run_id,
        "ts": int(total_end)
    })
    write_evt({
        "type": "workflow_completed",
        "runId": run_id,
        "total_nodes": len(order),
        "succeeded": succeeded,
        "failed": failed,
        "total_duration_ms": int((total_end - start_ts) * 1000)
    })
    print('OK')

if __name__ == '__main__':
    main()
