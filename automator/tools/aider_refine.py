#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Tuple, List, Dict, Any, Set, Tuple as Tup

try:
    import yaml  # type: ignore
except Exception:
    yaml = None  # optional, used for YAML workflows

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")
RUNNER = os.path.join(ROOT, "runner.py")
REGISTRY_DIR = os.path.join(ROOT, "registry")
BACKLOG_DIR = os.path.join(ROOT, "backlog")
BACKLOG_ACTIONS = os.path.join(BACKLOG_DIR, "actions.jsonl")

# JSON-only LLM helper (OpenRouter/Ollama via aider client path reused)
try:
    from automator.tools.schema_agent import llm_complete as _json_llm_complete  # type: ignore
except Exception:
    _json_llm_complete = None


def run_cmd(cmd: list, cwd: str = None, env: dict = None, timeout: int = 180) -> Tuple[int, str, str]:
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, (proc.stdout or ""), (proc.stderr or "")


def _yaml_is_valid(path: str) -> bool:
    if yaml is None:
        return True
    try:
        with open(path, "r", encoding="utf-8") as f:
            yaml.safe_load(f)
        return True
    except Exception:
        return False


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _nodes_min_shape_ok(path: str) -> tuple[bool, str]:
    try:
        is_yaml = (path.endswith('.yaml') or path.endswith('.yml')) and yaml is not None
        with open(path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f) if is_yaml else json.load(f)
        nodes = data.get('nodes') if isinstance(data, dict) else None
        if not isinstance(nodes, list):
            return False, "nodes must be a list"
        for idx, n in enumerate(nodes):
            if not isinstance(n, dict):
                return False, f"node[{idx}] not an object"
            for req in ('id', 'actionRef', 'schemaVersion', 'input'):
                if req not in n:
                    return False, f"node[{idx}] missing '{req}'"
            if not isinstance(n['input'], dict):
                return False, f"node[{idx}].input must be object"
        return True, ""
    except Exception as e:
        return False, f"parse_error: {e}"


def validate(workflow_path: str) -> Tuple[bool, str]:
    rc, out, err = run_cmd([AUTOMATOR, "validate", workflow_path], cwd=ROOT)
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def dry_run(workflow_path: str) -> Tuple[bool, str]:
    rc, out, err = run_cmd([AUTOMATOR, "dry-run", workflow_path], cwd=ROOT)
    # runner prints OK on success; on failure it prints NODE_FAILED to stdout then exits nonzero
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def run_workflow(workflow_path: str) -> Tuple[bool, str]:
    rc, out, err = run_cmd([AUTOMATOR, "run", workflow_path], cwd=ROOT, timeout=600)
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def build_instruction(goal_md_text: str, workflow_text: str, last_output: str, spec_text: str | None = None) -> str:
    return f"""
Goal (markdown):
{goal_md_text}

Goal Spec (JSON):
```
{spec_text or '(none provided)'}
```

Current workflow YAML:
```
{workflow_text}
```

Previous attempt output / errors:
```
{last_output}
```

Task:
- Modify the workflow so that it satisfies the Goal Spec. If actions are missing, implement them in automator/runner.py following existing patterns (raise RetryableError for transient errors, PermanentError for permanent ones).
- Prefer editing the provided workflow file directly; use whole-file replacement if easier.
- Ensure: (1) automator validate passes (2) automator dry-run passes (3) automator run succeeds (4) automator check --spec passes.
- Important schema hints:
  - plugin.transform.jq:v1 -> input.requires: data (any JSON), expression (string). Do NOT use 'script'.
  - plugin.files.write:v1 -> input.requires: path (string), content (string), optional overwrite (bool).
- If a registry entry is needed, add it under automator/registry/ with v1 schema similar to existing ones.
""".strip()


def build_instruction_yaml_fix(workflow_text: str, last_output: str) -> str:
    return f"""
Fix only the YAML formatting and structure of the following workflow. Do not change semantics or introduce new actions.

Current workflow YAML:
```
{workflow_text}
```

Parser error output:
```
{last_output}
```

Requirements:
- Produce valid YAML that parses with safe_load
- Preserve keys: kind=process, version, metadata, nodes
- Do not invent or remove nodes, only correct indentation/format
- Return the corrected YAML only
""".strip()


def build_instruction_schema_fix(workflow_text: str, problem: str) -> str:
    return f"""
Fix only the node shapes in this workflow so that each node has required fields.

Current workflow YAML:
```
{workflow_text}
```

Detected problem:
```
{problem}
```

Requirements:
- For every node ensure keys exist: id (string), actionRef (string), schemaVersion (string like v1), input (object)
- Do not remove or add nodes; do not change action semantics
- Return the corrected YAML only
""".strip()


def _llm_yaml_repair(mode: str, workflow_text: str, problem: str, goal_md_text: str) -> str | None:
    """Use JSON-only LLM to produce corrected YAML under key 'yaml'."""
    if _json_llm_complete is None:
        return None
    sys_prompt = (
        "You are a JSON-only YAML repair agent. Output STRICT JSON only.\n"
        "Return an object with key 'yaml' containing the corrected workflow YAML string.\n"
        "Do not include any other keys."
    )
    user = (
        f"MODE: {mode}\n\n"
        f"GOAL (markdown):\n{goal_md_text[:2000]}\n\n"
        f"CURRENT_YAML:\n" + workflow_text + "\n\n"
        f"PROBLEM:\n{problem}\n\n"
        "Constraints:\n"
        "- Preserve semantics and nodes; only fix formatting/required fields as needed.\n"
        "- Ensure top-level keys: kind=process, version, metadata, nodes.\n"
        "- For each node, ensure id, actionRef, schemaVersion, input (object).\n"
        "- Return ONLY JSON like {\"yaml\": \"...\"}.\n"
        "Example minimal response: {\"yaml\": \"kind: process\\nversion: '1'\\nmetadata: {name: x, createdAt: 2025-01-01T00:00:00Z, risk: low, termination: {maxNodes: 5, maxRuntimeMs: 10000}}\\nnodes: []\"}"
    )
    out = _json_llm_complete(os.environ.get("REVIEWER_MODEL", "openrouter/meta-llama/llama-3.3-70b-instruct:free"), sys_prompt + "\n\n" + user, timeout=180)
    try:
        start = out.find('{'); end = out.rfind('}')
        data = json.loads(out[start:end+1]) if start >= 0 and end > start else {}
        y = data.get('yaml') if isinstance(data, dict) else None
        if not isinstance(y, str):
            return None
        # Sanity: ensure YAML parses and minimal shape ok
        tmp_path = os.path.join(str(Path(ROOT)/'runs'), f'_repair_{int(time.time())}.yaml')
        _write_text(tmp_path, y)
        if _yaml_is_valid(tmp_path):
            ok_shape, _ = _nodes_min_shape_ok(tmp_path)
            if ok_shape:
                return y
        return None
    except Exception:
        return None


def build_instruction_constrained(
    goal_md_text: str,
    workflow_text: str,
    last_output: str,
    allowed_actions: List[str],
    unknown_actions: List[str],
    spec_text: str | None = None,
    catalog_text: str | None = None,
) -> str:
    allowed_list = "\n".join(f"- {a}" for a in allowed_actions)
    unknown_list = "\n".join(f"- {u}" for u in unknown_actions) or "- (none)"
    base = f"""
Goal (markdown):
{goal_md_text}

Goal Spec (JSON):
```
{spec_text or '(none provided)'}
```

Current workflow YAML:
```
{workflow_text}
```

Previous attempt output / errors:
```
{last_output}
```

Task:
- Replace all unknown actions with one of the ALLOWED ACTIONS below. Do NOT invent new actions.
- Unknown actions detected:
{unknown_list}
- ALLOWED ACTIONS (exact actionRef + schemaVersion):
{allowed_list}
- Only modify the provided workflow file directly; use whole-file replacement if easier.
- Ensure: (1) automator validate passes (2) automator dry-run passes (3) automator run succeeds (4) automator check --spec passes.
""".strip()
    if catalog_text:
        base += "\n\nAction Catalog (allowed actions and input schemas):\n" + catalog_text.strip()
    return base


def _parse_workflow_actions(path: str) -> List[tuple[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    data: Dict[str, Any]
    try:
        if (path.endswith(".yaml") or path.endswith(".yml")) and yaml is not None:
            data = yaml.safe_load(text)
        else:
            data = json.loads(text)
    except Exception:
        return []
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(nodes, list):
        return []
    out: List[tuple[str, str]] = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        ar = n.get("actionRef")
        sv = n.get("schemaVersion") or "v1"
        if isinstance(ar, str) and isinstance(sv, str):
            out.append((ar, sv))
    return out


def _fix_jq_input_shape(path: str) -> bool:
    """Ensure plugin.transform.jq nodes use 'expression' instead of 'script'.
    Returns True if a change was written.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        is_yaml = (path.endswith(".yaml") or path.endswith(".yml")) and yaml is not None
        data = yaml.safe_load(text) if is_yaml else json.loads(text)
        changed = False
        nodes = data.get("nodes") if isinstance(data, dict) else None
        if isinstance(nodes, list):
            for n in nodes:
                if not isinstance(n, dict):
                    continue
                if n.get("actionRef") == "plugin.transform.jq" and isinstance(n.get("input"), dict):
                    inp = n["input"]
                    if "script" in inp and "expression" not in inp:
                        inp["expression"] = inp.pop("script")
                        changed = True
        if changed:
            with open(path, "w", encoding="utf-8") as f:
                if is_yaml:
                    yaml.safe_dump(data, f, sort_keys=False)
                else:
                    json.dump(data, f, indent=2)
        return changed
    except Exception:
        return False


def _fix_files_write_input_shape(path: str) -> bool:
    """Ensure plugin.files.write nodes use 'content' instead of 'data'.
    Returns True if a change was written.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        is_yaml = (path.endswith(".yaml") or path.endswith(".yml")) and yaml is not None
        data = yaml.safe_load(text) if is_yaml else json.loads(text)
        changed = False
        nodes = data.get("nodes") if isinstance(data, dict) else None
        if isinstance(nodes, list):
            for n in nodes:
                if not isinstance(n, dict):
                    continue
                if n.get("actionRef") == "plugin.files.write" and isinstance(n.get("input"), dict):
                    inp = n["input"]
                    if "content" not in inp and "data" in inp:
                        inp["content"] = inp.pop("data")
                        changed = True
        if changed:
            with open(path, "w", encoding="utf-8") as f:
                if is_yaml:
                    yaml.safe_dump(data, f, sort_keys=False)
                else:
                    json.dump(data, f, indent=2)
        return changed
    except Exception:
        return False


def _load_registry_entries(registry_dir: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    try:
        for name in os.listdir(registry_dir):
            if not name.endswith('.json'):
                continue
            p = os.path.join(registry_dir, name)
            with open(p, 'r', encoding='utf-8') as f:
                doc = json.load(f)
            plugin = doc.get('name')
            versions = doc.get('versions') or {}
            if not isinstance(plugin, str) or not isinstance(versions, dict):
                continue
            for action, ver_map in versions.items():
                if not isinstance(ver_map, dict):
                    continue
                for ver, meta in ver_map.items():
                    entries.append({
                        'plugin': plugin,
                        'action': action,
                        'version': ver,
                        'inputSchema': meta.get('inputSchema') or {},
                    })
    except Exception:
        pass
    return entries


def _format_catalog(entries: List[Dict[str, Any]], allowed: Set[Tup[str, str, str]]) -> str:
    lines: List[str] = []
    for e in entries:
        trip = (e['plugin'], e['action'], e['version'])
        if trip not in allowed:
            continue
        action_ref = f"{e['plugin']}.{e['action']}"
        input_schema = e.get('inputSchema') or {}
        req = input_schema.get('required') or []
        props = list((input_schema.get('properties') or {}).keys())
        lines.append(f"- {action_ref} (schemaVersion={e['version']}): required={req}, properties={props}")
    return "\n".join(lines)


def _append_action_backlog(plugin: str, action: str, version: str, rationale: str, source: str, workflow_path: str) -> None:
    os.makedirs(BACKLOG_DIR, exist_ok=True)
    # Dedupe: skip if already in registry or backlog
    reg_path = os.path.join(REGISTRY_DIR, f"{plugin}.{action}.{version}.json")
    if os.path.exists(reg_path):
        return
    try:
        with open(BACKLOG_ACTIONS, 'r', encoding='utf-8') as f:
            for ln in f:
                try:
                    obj = json.loads(ln)
                except Exception:
                    continue
                if obj.get('plugin') == plugin and obj.get('action') == action and (obj.get('version') or 'v1') == version:
                    return
    except Exception:
        pass
    entry = {
        "id": int(time.time() * 1000),
        "plugin": plugin,
        "action": action,
        "version": version,
        "title": f"Proposed action {plugin}.{action}",
        "rationale": rationale,
        "status": "queued",
        "proposedBy": source,
        "workflow": workflow_path,
        "createdAt": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        "inputSchema": {"type": "object", "additionalProperties": True},
        "outputSchema": {"type": "object", "additionalProperties": True},
    }
    with open(BACKLOG_ACTIONS, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry) + "\n")


def aider_run(message: str, files: list, model: str, timeout_s: int, cwd_dir: str, env: dict) -> Tuple[bool, str]:
    # Prepare environment to route OpenRouter through OpenAI SDK if present
    env = os.environ.copy()
    if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
        env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
    env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(message)
        msg_path = f.name

    cmd = [
        "aider",
        "--no-pretty", "--no-stream", "--yes-always", "--no-git", "--edit-format", "whole",
        "--model", model,
        "--message-file", msg_path,
        *files,
    ]
    try:
        rc, out, err = run_cmd(cmd, cwd=cwd_dir, env=env, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return False, "aider timed out"
    return (rc == 0), (out + err)


def _aider_run_with_yaml_guard(message: str, files: list, model: str, timeout_s: int, cwd_dir: str, env: dict) -> Tuple[bool, str]:
    wf_path = next((f for f in files if f.endswith(".yaml") or f.endswith(".yml")), None)
    backup = _read_text(wf_path) if wf_path else ""
    ok, log = aider_run(message, files, model, timeout_s, cwd_dir, env)
    if ok and wf_path and not _yaml_is_valid(wf_path):
        if backup:
            _write_text(wf_path, backup)
        return False, log + "\n[YAML_GUARD] Reverted invalid YAML change"
    return ok, log


def preflight_model_env(model: str) -> Tuple[bool, str]:
    # Ensure aider is available
    try:
        rc, out, err = run_cmd(["aider", "--version"], timeout=10)
        if rc != 0:
            return False, "aider not available in PATH"
    except Exception:
        return False, "aider not available in PATH"

    # For OpenRouter models, require API key
    if model.startswith("openrouter/"):
        if not os.environ.get("OPENROUTER_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
            return False, "OPENROUTER_API_KEY (or OPENAI_API_KEY) not set for openrouter models"
    # For Ollama models, ensure daemon is available
    if model.startswith("ollama/"):
        try:
            rc, _, _ = run_cmd(["ollama", "list"], timeout=10)
            if rc != 0:
                return False, "ollama not available or daemon not running"
        except Exception:
            return False, "ollama not available or daemon not running"
    return True, ""


def main() -> None:
    ap = argparse.ArgumentParser(description="Refine a workflow using Aider until it validates and runs")
    ap.add_argument("workflow", help="Path to workflow YAML/JSON file")
    ap.add_argument("--goal-doc", default=os.path.join(os.path.dirname(ROOT), ".automator", "goals", "latest.md"), help="Path to goal markdown doc")
    ap.add_argument("--model", default="openrouter/meta-llama/llama-3.3-70b-instruct:free", help="Aider model (use openrouter/<model> or ollama/<model>)")
    ap.add_argument("--max-iters", type=int, default=5, help="Maximum refinement iterations")
    ap.add_argument("--spec", help="Optional goal spec JSON to enforce compliance")
    ap.add_argument("--timeout", type=int, default=900, help="Per-aider-call timeout seconds")
    args = ap.parse_args()
    # Normalize key paths to absolute to avoid CWD-related issues
    workflow_path = os.path.abspath(args.workflow)
    goal_doc_path = os.path.abspath(args.goal_doc) if args.goal_doc else None
    spec_path = os.path.abspath(args.spec) if args.spec else None

    # Load goal doc (optional)
    goal_md_text = ""
    try:
        if goal_doc_path and os.path.exists(goal_doc_path):
            with open(goal_doc_path, "r", encoding="utf-8") as f:
                goal_md_text = f.read()[:20000]
    except Exception:
        goal_md_text = ""

    # Preflight
    ok_env, msg = preflight_model_env(args.model)
    if not ok_env:
        print(f"REFINE_SETUP_ERROR: {msg}")
        raise SystemExit(2)

    # Run log directory
    run_dir = Path(ROOT) / "runs" / f"refine_{int(time.time())}"
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"[refine] logs: {run_dir}")
    print(f"[refine] model: {args.model}")
    print(f"[refine] workflow: {workflow_path}")
    if goal_doc_path:
        print(f"[refine] goal_doc: {goal_doc_path}")
    if spec_path:
        print(f"[refine] spec: {spec_path}")
    print(f"[refine] timeout_per_call_s: {args.timeout}; max_iters: {args.max_iters}")

    # Iterative loop
    for i in range(1, args.max_iters + 1):
        iter_dir = run_dir / f"iter_{i}"
        iter_dir.mkdir(exist_ok=True)

        # Guardrail: quick auto-fix for jq schema ('script' -> 'expression')
        try:
            _fix_jq_input_shape(workflow_path)
            _fix_files_write_input_shape(workflow_path)
        except Exception:
            pass

        # Guardrail: prevent use of unimplemented actions by rewriting workflow first
        try:
            actions = _parse_workflow_actions(workflow_path)
            # Build dynamic allowed set: registry ∩ runner-supported
            registry_entries = _load_registry_entries(os.path.join(ROOT, 'registry'))
            runner_supported: Set[Tup[str, str, str]] = {
                ('plugin.http', 'get', 'v1'),
                ('plugin.http', 'post', 'v1'),
                ('plugin.files', 'write', 'v1'),
                ('plugin.transform', 'xml2json', 'v1'),
                ('plugin.transform', 'jq', 'v1'),
                ('plugin.llm', 'complete', 'v1'),
                ('plugin.html', 'extract_xml', 'v1'),
                ('plugin.xml', 'extract_data', 'v1'),
                ('plugin.core', 'echo', 'v1'),
            }
            registry_triplets: Set[Tup[str, str, str]] = set(
                (e['plugin'], e['action'], e['version']) for e in registry_entries
            )
            allowed_triplets: Set[Tup[str, str, str]] = registry_triplets.intersection(runner_supported)
            # Convert to actionRef format for comparison with workflow
            allowed_set = {
                (f"{p}.{a}", v) for (p, a, v) in allowed_triplets
            }
            unknown_pairs = [(ar, sv) for ar, sv in actions if (ar, sv) not in allowed_set]
            unknown = [f"{ar} (schemaVersion={sv})" for ar, sv in unknown_pairs]
            if unknown:
                (iter_dir / "unknown_actions.txt").write_text("\n".join(unknown), encoding="utf-8")
                # Enqueue proposals to backlog for each unknown action
                for ar, sv in unknown_pairs:
                    parts = ar.split('.')
                    if len(parts) >= 3:
                        plugin = '.'.join(parts[:2])
                        action = parts[2]
                        _append_action_backlog(
                            plugin, action, sv,
                            rationale=f"Encountered unknown action during refine for {os.path.basename(workflow_path)}",
                            source="refine",
                            workflow_path=workflow_path,
                        )
                with open(workflow_path, "r", encoding="utf-8") as f:
                    wf_text = f.read()
                spec_text: str | None = None
                if spec_path and os.path.exists(spec_path):
                    try:
                        spec_text = Path(spec_path).read_text(encoding="utf-8")[:20000]
                    except Exception:
                        spec_text = None
                allowed_actions_human = [
                    f"{p}.{a} (schemaVersion={v})" for (p, a, v) in sorted(allowed_triplets)
                ]
                catalog_text = _format_catalog(registry_entries, allowed_triplets)
                msg = build_instruction_constrained(
                    goal_md_text,
                    wf_text,
                    "Unknown actions present in workflow; replace with allowed ones.",
                    allowed_actions_human,
                    unknown,
                    spec_text,
                    catalog_text,
                )
                (iter_dir / "instruction.md").write_text(msg, encoding="utf-8")
                env = os.environ.copy()
                if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
                    env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
                env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")
                files = [workflow_path]
                if spec_path:
                    files.append(spec_path)
                aider_summary = {
                    "model": args.model,
                    "files": files,
                    "instruction": str((iter_dir / "instruction.md")),
                    "timeout_s": args.timeout,
                }
                (iter_dir / "aider.call.json").write_text(json.dumps(aider_summary, indent=2), encoding="utf-8")
                print(f"[iter {i}] unknown actions found; asking aider to replace with allowed ones. files={files}")
                ok, log = _aider_run_with_yaml_guard(msg, files, args.model, args.timeout, os.path.dirname(ROOT), env)
                (iter_dir / "aider.out").write_text(log, encoding="utf-8")
                if not ok:
                    print(f"[iter {i}] aider FAILED (unknown-actions path)\n{log[:500]}...")
                # Re-loop to re-check and then validate
                continue
        except Exception:
            pass

        print(f"[iter {i}] validate...")
        v_ok, v_out = validate(workflow_path)
        (iter_dir / "validate.out").write_text(v_out, encoding="utf-8")
        if not v_ok:
            # show brief reason
            try:
                tail = "\n".join([ln for ln in v_out.strip().splitlines()[-5:]])
                print(f"[iter {i}] validate FAILED; reason:\n{tail}")
            except Exception:
                print(f"[iter {i}] validate FAILED; invoking aider to fix YAML")
            # Ask aider to fix validation errors (YAML adjustments)
            with open(workflow_path, "r", encoding="utf-8") as f:
                wf_text = f.read()
            spec_text: str | None = None
            if spec_path and os.path.exists(spec_path):
                try:
                    spec_text = Path(spec_path).read_text(encoding="utf-8")[:20000]
                except Exception:
                    spec_text = None
            # If YAML parser error, try JSON-only YAML repair first
            if "ScannerError" in v_out or "could not find expected ':'" in v_out:
                repaired = _llm_yaml_repair("yaml_fix", wf_text, v_out, goal_md_text)
                if repaired:
                    _write_text(workflow_path, repaired)
                    continue
                msg = build_instruction_yaml_fix(wf_text, v_out)
            else:
                # If minimal node shape is violated, prefer JSON-only schema repair
                ok_shape, problem = _nodes_min_shape_ok(workflow_path)
                if not ok_shape:
                    repaired = _llm_yaml_repair("schema_fix", wf_text, problem, goal_md_text)
                    if repaired:
                        _write_text(workflow_path, repaired)
                        continue
                    msg = build_instruction_schema_fix(wf_text, problem)
                else:
                    msg = build_instruction(goal_md_text, wf_text, v_out, spec_text)
            (iter_dir / "instruction.md").write_text(msg, encoding="utf-8")
            env = os.environ.copy()
            if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
                env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
            env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")
            # Limit to workflow file for validate schema/YAML fixes
            files = [workflow_path]
            if spec_path:
                files.append(spec_path)
            # Log aider call summary
            aider_summary = {
                "model": args.model,
                "files": files,
                "instruction": str((iter_dir / "instruction.md")),
                "timeout_s": args.timeout,
            }
            (iter_dir / "aider.call.json").write_text(json.dumps(aider_summary, indent=2), encoding="utf-8")
            print(f"[iter {i}] aider call ? model={args.model} files={files}")
            ok, log = _aider_run_with_yaml_guard(msg, files, args.model, args.timeout, os.path.dirname(ROOT), env)
            (iter_dir / "aider.out").write_text(log, encoding="utf-8")
            if not ok:
                print(f"[iter {i}] aider FAILED (validate path)\n{log[:500]}...")
                continue
            else:
                print(f"[iter {i}] aider applied changes (validate path)")
                continue

        print(f"[iter {i}] dry-run...")
        d_ok, d_out = dry_run(workflow_path)
        (iter_dir / "dry_run.out").write_text(d_out, encoding="utf-8")
        if not d_ok:
            print(f"[iter {i}] dry-run FAILED; invoking aider to fix actions")
            with open(workflow_path, "r", encoding="utf-8") as f:
                wf_text = f.read()
            # Include runner for possible action implementations
            spec_text = None
            if spec_path and os.path.exists(spec_path):
                try:
                    spec_text = Path(spec_path).read_text(encoding="utf-8")[:20000]
                except Exception:
                    spec_text = None
            msg = build_instruction(goal_md_text, wf_text, d_out, spec_text)
            (iter_dir / "instruction.md").write_text(msg, encoding="utf-8")
            env = os.environ.copy()
            if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
                env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
            env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")
            # Try workflow-only first for dry-run edits; runner only if needed in later loops
            files = [workflow_path]
            if spec_path:
                files.append(spec_path)
            aider_summary = {
                "model": args.model,
                "files": files,
                "instruction": str((iter_dir / "instruction.md")),
                "timeout_s": args.timeout,
            }
            (iter_dir / "aider.call.json").write_text(json.dumps(aider_summary, indent=2), encoding="utf-8")
            print(f"[iter {i}] aider call ? model={args.model} files={files}")
            ok, log = _aider_run_with_yaml_guard(msg, files, args.model, args.timeout, os.path.dirname(ROOT), env)
            (iter_dir / "aider.out").write_text(log, encoding="utf-8")
            if not ok:
                print(f"[iter {i}] aider FAILED (dry-run path)\n{log[:500]}...")
                continue
            else:
                print(f"[iter {i}] aider applied changes (dry-run path)")
                continue

        print(f"[iter {i}] run...")
        r_ok, r_out = run_workflow(workflow_path)
        (iter_dir / "run.out").write_text(r_out, encoding="utf-8")
        if r_ok:
            # Optional compliance check
            if spec_path and os.path.exists(spec_path):
                print(f"[iter {i}] check against spec...")
                rc, cout, cerr = run_cmd([AUTOMATOR, "check", workflow_path, "--spec", spec_path], cwd=ROOT)
                (iter_dir / "check.out").write_text((cout + cerr), encoding="utf-8")
                if rc != 0:
                    print(f"[iter {i}] check FAILED; invoking aider to satisfy spec")
                    with open(workflow_path, "r", encoding="utf-8") as f:
                        wf_text = f.read()
                    spec_text = None
                    if spec_path and os.path.exists(spec_path):
                        try:
                            spec_text = Path(spec_path).read_text(encoding="utf-8")[:20000]
                        except Exception:
                            spec_text = None
                    msg = build_instruction(goal_md_text, wf_text, cout + cerr, spec_text)
                    (iter_dir / "instruction.md").write_text(msg, encoding="utf-8")
                    env = os.environ.copy()
                    if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
                        env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
                    env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")
                    files = [workflow_path, RUNNER]
                    if spec_path:
                        files.append(spec_path)
                    aider_summary = {
                        "model": args.model,
                        "files": files,
                        "instruction": str((iter_dir / "instruction.md")),
                        "timeout_s": args.timeout,
                    }
                    (iter_dir / "aider.call.json").write_text(json.dumps(aider_summary, indent=2), encoding="utf-8")
                    print(f"[iter {i}] aider call ? model={args.model} files={files}")
                    ok, log = _aider_run_with_yaml_guard(msg, files, args.model, args.timeout, os.path.dirname(ROOT), env)
                    (iter_dir / "aider.out").write_text(log, encoding="utf-8")
                    if not ok:
                        print(f"[iter {i}] aider FAILED (check path)\n{log[:500]}...")
                        continue
                else:
                    print("SUCCESS")
                    return
            else:
                print("SUCCESS")
                return
        else:
            print(f"[iter {i}] run FAILED; invoking aider to fix runtime errors")
            with open(workflow_path, "r", encoding="utf-8") as f:
                wf_text = f.read()
            spec_text = None
            if spec_path and os.path.exists(spec_path):
                try:
                    spec_text = Path(spec_path).read_text(encoding="utf-8")[:20000]
                except Exception:
                    spec_text = None
            msg = build_instruction(goal_md_text, wf_text, r_out, spec_text)
            (iter_dir / "instruction.md").write_text(msg, encoding="utf-8")
            env = os.environ.copy()
            if env.get("OPENROUTER_API_KEY") and not env.get("OPENAI_API_KEY"):
                env["OPENAI_API_KEY"] = env["OPENROUTER_API_KEY"]
            env.setdefault("OPENAI_API_BASE", "https://openrouter.ai/api/v1")
            files = [workflow_path, RUNNER]
            if spec_path:
                files.append(spec_path)
            aider_summary = {
                "model": args.model,
                "files": files,
                "instruction": str((iter_dir / "instruction.md")),
                "timeout_s": args.timeout,
            }
            (iter_dir / "aider.call.json").write_text(json.dumps(aider_summary, indent=2), encoding="utf-8")
            print(f"[iter {i}] aider call ? model={args.model} files={files}")
            ok, log = _aider_run_with_yaml_guard(msg, files, args.model, args.timeout, os.path.dirname(ROOT), env)
            (iter_dir / "aider.out").write_text(log, encoding="utf-8")
            if not ok:
                print(f"[iter {i}] aider FAILED (run path)\n{log[:500]}...")
                continue

    print(f"FAILED: Max iterations reached. See logs in {run_dir}")


if __name__ == "__main__":
    main()
