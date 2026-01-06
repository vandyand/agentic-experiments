#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Tuple, Set, TypedDict
import requests  # type: ignore

try:
    import yaml  # type: ignore
except Exception:
    yaml = None

try:
    import jsonpatch  # type: ignore
except Exception:  # pragma: no cover
    jsonpatch = None

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")
REGISTRY_DIR = os.path.join(ROOT, "registry")

# JSON-only LLM helper (OpenRouter/Ollama via existing helper)
try:
    from automator.tools.schema_agent import llm_complete as _json_llm_complete  # type: ignore
except Exception:
    _json_llm_complete = None

# Optional schema adapter for stricter validation
try:
    from automator.tools import schema_automata_adapter as _schema_adapt  # type: ignore
except Exception:
    _schema_adapt = None  # type: ignore


class PatchResponse(TypedDict):
    patch: List[Dict[str, Any]]


# Single canonical JSON Schema for patch responses
PATCH_OP_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["op", "path"],
    "properties": {
        "op": {"type": "string", "enum": ["add", "remove", "replace"]},
        "path": {"type": "string"},
        "value": {}
    },
    "additionalProperties": False
}
PATCH_SCHEMA: Dict[str, Any] = {"type": "array", "items": PATCH_OP_SCHEMA}

def _read_ir(path: str) -> Tuple[Dict[str, Any] | None, str]:
    try:
        text = Path(path).read_text(encoding="utf-8")
        if (path.endswith(".yaml") or path.endswith(".yml")) and yaml is not None:
            return yaml.safe_load(text), text
        return json.loads(text), text
    except Exception:
        return None, ""


def _write_ir(path: str, data: Dict[str, Any]) -> None:
    is_yaml = (path.endswith(".yaml") or path.endswith(".yml")) and yaml is not None
    if is_yaml:
        Path(path).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    else:
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


def _run(cmd: List[str], timeout: int = 180) -> Tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def validate(path: str) -> Tuple[bool, str]:
    rc, out, err = _run([AUTOMATOR, "validate", path])
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def dry_run(path: str) -> Tuple[bool, str]:
    rc, out, err = _run([AUTOMATOR, "dry-run", path])
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def run_workflow(path: str) -> Tuple[bool, str]:
    rc, out, err = _run([AUTOMATOR, "run", path], timeout=600)
    ok = rc == 0 and (out.strip().endswith("OK") or out.strip() == "OK")
    return ok, (out + err)


def _parse_workflow_actions(path: str) -> List[tuple[str, str]]:
    data, _ = _read_ir(path)
    if not isinstance(data, dict):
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


def _format_catalog(entries: List[Dict[str, Any]], allowed: Set[Tuple[str, str, str]]) -> str:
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


ALLOWED_PATH_PREFIXES = (
    "/nodes/",
    "/metadata/entryNodes",
    "/metadata/termination",
)


def _patch_paths_allowed(patch_ops: List[Dict[str, Any]]) -> bool:
    for op in patch_ops:
        path = op.get("path")
        if not isinstance(path, str):
            return False
        if not any(path.startswith(prefix) for prefix in ALLOWED_PATH_PREFIXES):
            return False
    return True


def _validate_patch_ops(patch_ops: List[Dict[str, Any]]) -> Tuple[bool, str]:
    allowed_ops = {"add", "remove", "replace"}
    for idx, op in enumerate(patch_ops):
        if not isinstance(op, dict):
            return False, f"patch[{idx}] not object"
        o = op.get("op")
        p = op.get("path")
        if o not in allowed_ops:
            return False, f"patch[{idx}].op unsupported: {o}"
        if not isinstance(p, str) or not p.startswith('/'):
            return False, f"patch[{idx}].path invalid"
        if o in ("add", "replace") and "value" not in op:
            return False, f"patch[{idx}] missing value"
        if o == "remove" and "value" in op:
            return False, f"patch[{idx}] remove must not include value"
        # Disallow dangerous path segments
        if ".." in p or "~1" in p:
            return False, f"patch[{idx}].path contains illegal segments"
    return True, ""


def _schema_validate_patch_ops(patch_ops: List[Dict[str, Any]]) -> Tuple[bool, str]:
    if _schema_adapt is None:
        return True, ""
    vs = _schema_adapt.vet_schema(PATCH_SCHEMA)  # type: ignore[attr-defined]
    ok, err = _schema_adapt.validate_instance(vs, patch_ops)  # type: ignore[attr-defined]
    return (bool(ok), str(err or ""))


def _apply_patch(doc: Dict[str, Any], patch_ops: List[Dict[str, Any]]) -> Tuple[Dict[str, Any] | None, str]:
    if jsonpatch is None:
        return None, "jsonpatch module not available"
    try:
        patched = jsonpatch.JsonPatch(patch_ops).apply(deepcopy(doc), in_place=False)
        if not isinstance(patched, dict):
            return None, "Patched document is not an object"
        return patched, ""
    except Exception as e:  # pragma: no cover
        return None, str(e)


def _build_patch_prompt(goal_md_text: str, workflow_text: str, last_output: str, allowed_actions: List[str] | None, catalog_text: str | None) -> str:
    sys_prompt = (
        "You are a JSON-only patch agent. Output STRICT JSON only.\n"
        "Return an object with key 'patch' that is a JSON Patch (RFC6902) array.\n"
        "Limit to operations: add, replace, remove. Keep patch minimal and safe.\n"
        "Modify only within /nodes, /metadata/entryNodes, /metadata/termination.\n"
        "Do NOT invent actions; use only allowed actionRefs if replacements are needed.\n"
    )
    few_shot = (
        "EXAMPLES (do not copy literally; adapt paths):\n"
        "- If validator says: INPUT_SCHEMA_ERROR in node call: Missing required field 'url'\n"
        "  Then add a minimal value at /nodes/0/input/url.\n"
        "  Patch: {\"patch\":[{\"op\":\"add\",\"path\":\"/nodes/0/input/url\",\"value\":\"https://example.com\"}]}\n"
        "- If jq expects 'expression' but found 'jq' key: replace key name under the jq node input.\n"
        "  Patch: {\"patch\":[{\"op\":\"add\",\"path\":\"/nodes/2/input/expression\",\"value\":\".items[0]\"},{\"op\":\"remove\",\"path\":\"/nodes/2/input/jq\"}]}\n"
    )
    user = [
        f"GOAL:\n{goal_md_text[:4000]}",
        "CURRENT_WORKFLOW (YAML or JSON):\n" + workflow_text,
        "PREVIOUS_ERRORS:\n" + last_output[:4000],
        few_shot,
    ]
    if allowed_actions:
        user.append("ALLOWED_ACTIONS (actionRef with schemaVersion):\n" + "\n".join(f"- {a}" for a in allowed_actions))
    if catalog_text:
        user.append("ACTION_CATALOG:\n" + catalog_text)
    user.append(
        "Respond ONLY with JSON of the form {\"patch\": [ {\"op\": \"replace\", \"path\": \"/nodes/0/input/foo\", \"value\": 1} ] }."
    )
    return sys_prompt + "\n\n" + "\n\n".join(user)


def _llm_propose_patch(goal_md_text: str, workflow_text: str, last_output: str, allowed_actions: List[str] | None, catalog_text: str | None, timeout_s: int, model: str) -> List[Dict[str, Any]]:
    if _json_llm_complete is None:
        return []
    prompt = _build_patch_prompt(goal_md_text, workflow_text, last_output, allowed_actions, catalog_text)
    out = _json_llm_complete(os.environ.get("PATCH_MODEL", model), prompt, timeout=timeout_s)
    try:
        start = out.find('{'); end = out.rfind('}')
        data: PatchResponse = json.loads(out[start:end+1]) if start >= 0 and end > start else {"patch": []}  # type: ignore
        patch = data.get("patch")
        return patch if isinstance(patch, list) else []
    except Exception:
        return []


def _llm_propose_patch_jsonschema(goal_md_text: str, workflow_text: str, last_output: str, allowed_actions: List[str] | None, catalog_text: str | None, timeout_s: int, model: str) -> List[Dict[str, Any]]:
    api_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    api_base = os.environ.get("OPENAI_API_BASE") or "https://openrouter.ai/api/v1"
    if not api_key:
        return []
    prompt = _build_patch_prompt(goal_md_text, workflow_text, last_output, allowed_actions, catalog_text)
    schema = {"name": "patch_response", "strict": True, "schema": {"type": "object", "required": ["patch"], "properties": {"patch": PATCH_SCHEMA}, "additionalProperties": False}}
    try:
        url = api_base.rstrip('/') + "/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": model.replace("openrouter/", ""),
            "messages": [
                {"role": "system", "content": "Return ONLY JSON matching the provided json_schema. No prose."},
                {"role": "user", "content": prompt}
            ],
            "response_format": {"type": "json_schema", "json_schema": schema}
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout_s)
        if resp.status_code != 200:
            return []
        data = resp.json()
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            return []
        obj = json.loads(content)
        patch = obj.get("patch")
        return patch if isinstance(patch, list) else []
    except Exception:
        return []


def _error_count(text: str) -> int:
    if not isinstance(text, str):
        return 0
    cnt = 0
    for line in text.splitlines():
        ls = line.strip()
        if not ls:
            continue
        if ls.startswith('-') or 'ERROR' in ls or 'FAILED' in ls or 'NODE_FAILED' in ls or 'COMPILE_ERROR' in ls:
            cnt += 1
    return cnt


def _extract_focus_prefix(ir: Dict[str, Any], last_output: str) -> str | None:
    """Heuristically extract a node-focused JSON Pointer prefix like /nodes/2/input based on errors."""
    import re as _re
    node_id: str | None = None
    # Patterns seen in validator output
    for line in (last_output or '').splitlines():
        m = _re.search(r"in node\s+([\w-]+)", line)
        if m:
            node_id = m.group(1)
            break
        m2 = _re.search(r"node\s+([\w-]+):", line)
        if m2:
            node_id = m2.group(1)
            break
    if not node_id:
        return None
    nodes = ir.get('nodes') if isinstance(ir, dict) else None
    if not isinstance(nodes, list):
        return None
    for idx, n in enumerate(nodes):
        if isinstance(n, dict) and str(n.get('id')) == str(node_id):
            return f"/nodes/{idx}/input"
    return None


def _llm_propose_patch_jsonschema_targeted(goal_md_text: str, workflow_text: str, last_output: str, prefix: str, timeout_s: int, model: str) -> List[Dict[str, Any]]:
    """Ask for a single-op patch constrained to a specific path prefix."""
    api_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    api_base = os.environ.get("OPENAI_API_BASE") or "https://openrouter.ai/api/v1"
    if not api_key:
        return []
    sys_msg = "Return ONLY JSON matching the provided json_schema. No prose."
    user_msg = (
        "You must return a SINGLE-OP JSON Patch that fixes the error.\n"
        f"Allowed path prefix: {prefix} (patch.path MUST start with this).\n"
        "Keep the change minimal.\n\n"
        f"PREVIOUS_ERRORS:\n{(last_output or '')[:2000]}\n\nCURRENT_WORKFLOW:\n{workflow_text[:4000]}\n"
    )
    # Schema: array of exactly 1 item, with path pattern anchored to prefix
    schema = {
        "name": "patch_response_one",
        "strict": True,
        "schema": {
            "type": "object",
            "required": ["patch"],
            "properties": {
                "patch": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 1,
                    "items": {
                        "type": "object",
                        "required": ["op", "path"],
                        "properties": {
                            "op": {"type": "string", "enum": ["add", "remove", "replace"]},
                            "path": {"type": "string", "pattern": f"^{prefix}"},
                            "value": {}
                        },
                        "additionalProperties": False
                    }
                }
            },
            "additionalProperties": False
        }
    }
    try:
        url = api_base.rstrip('/') + "/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": model.replace("openrouter/", ""),
            "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_msg}],
            "response_format": {"type": "json_schema", "json_schema": schema}
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout_s)
        if resp.status_code != 200:
            return []
        data = resp.json()
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            return []
        obj = json.loads(content)
        patch = obj.get("patch")
        return patch if isinstance(patch, list) else []
    except Exception:
        return []


def _score_patch(base_ir: Dict[str, Any], candidate_ops: List[Dict[str, Any]], tmp_path: str, baseline_errs: int) -> Tuple[int, str, int]:
    """Apply candidate to a copy and return (score, reason, cand_errs). Higher is better.
    Scoring:
      +2 if validate OK, +1 if dry-run OK
      + (baseline_errs - cand_errs) if it reduces validator errors
    """
    applied, err = _apply_patch(base_ir, candidate_ops)
    if not isinstance(applied, dict):
        return (0, f"apply_failed:{err[:80]}", baseline_errs)
    try:
        _write_ir(tmp_path, applied)
    except Exception as e:
        return (0, f"write_failed:{e}", baseline_errs)
    v_ok, v_out = validate(tmp_path)
    score = 0
    cand_errs = _error_count(v_out)
    if v_ok:
        score += 2
        d_ok, _ = dry_run(tmp_path)
        if d_ok:
            score += 1
    # Error delta bonus
    if baseline_errs > 0 and cand_errs < baseline_errs:
        score += (baseline_errs - cand_errs)
    return (score, v_out[:100], cand_errs)


def main() -> None:
    ap = argparse.ArgumentParser(description="Refine a workflow using JSON Patch only, with schema validation")
    ap.add_argument("workflow", help="Path to workflow YAML/JSON file")
    ap.add_argument("--goal-doc", default=os.path.join(os.path.dirname(ROOT), ".automator", "goals", "latest.md"), help="Path to goal markdown doc")
    ap.add_argument("--model", default="openrouter/openai/gpt-4o-mini", help="Structured-output model (openrouter/..., ollama/...)")
    ap.add_argument("--max-iters", type=int, default=5, help="Maximum refinement iterations")
    ap.add_argument("--timeout", type=int, default=180, help="Per-LLM-call timeout seconds")
    args = ap.parse_args()

    workflow_path = os.path.abspath(args.workflow)
    goal_doc_path = os.path.abspath(args.goal_doc) if args.goal_doc else None

    # Load goal doc (optional)
    goal_md_text = ""
    try:
        if goal_doc_path and os.path.exists(goal_doc_path):
            goal_md_text = Path(goal_doc_path).read_text(encoding="utf-8")[:20000]
    except Exception:
        goal_md_text = ""

    # Ensure current IR loads
    ir, wf_text = _read_ir(workflow_path)
    if not isinstance(ir, dict):
        print("REFINE_PATCH_ERROR: cannot parse workflow; ensure valid YAML or JSON")
        raise SystemExit(2)

    # Iterative patch loop
    for i in range(1, args.max_iters + 1):
        print(f"[patch {i}] validate...")
        v_ok, v_out = validate(workflow_path)
        if v_ok:
            print(f"[patch {i}] dry-run...")
            d_ok, d_out = dry_run(workflow_path)
            if d_ok:
                print(f"[patch {i}] run...")
                r_ok, r_out = run_workflow(workflow_path)
                if r_ok:
                    print("SUCCESS")
                    return
                last_errors = r_out
            else:
                last_errors = d_out
        else:
            last_errors = v_out

        # Unknown action guard: build allowed actions set; enqueue unknowns to backlog for autosynth
        allowed_actions_human: List[str] | None = None
        catalog_text: str | None = None
        try:
            actions = _parse_workflow_actions(workflow_path)
            registry_entries = _load_registry_entries(REGISTRY_DIR)
            runner_supported: Set[Tuple[str, str, str]] = {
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
            registry_triplets: Set[Tuple[str, str, str]] = set(
                (e['plugin'], e['action'], e['version']) for e in registry_entries
            )
            allowed_triplets: Set[Tuple[str, str, str]] = registry_triplets.intersection(runner_supported)
            allowed_actions_human = [
                f"{p}.{a} (schemaVersion={v})" for (p, a, v) in sorted(allowed_triplets)
            ]
            catalog_text = _format_catalog(registry_entries, allowed_triplets)
            allowed_set = { (f"{p}.{a}", v) for (p,a,v) in allowed_triplets }
            unknown_pairs = [(ar, sv) for ar, sv in actions if (ar, sv) not in allowed_set]
            if unknown_pairs:
                # Enqueue to backlog and skip patching this round
                for ar, sv in unknown_pairs:
                    parts = ar.split('.')
                    if len(parts) >= 3:
                        plugin = '.'.join(parts[:2]); action = parts[2]
                        _append_action_backlog(plugin, action, sv, rationale=f"Encountered unknown action during refine for {os.path.basename(workflow_path)}", source="refine-patch", workflow_path=workflow_path)
                print(f"[patch {i}] unknown actions enqueued to backlog: {[f'{ar}:{sv}' for ar,sv in unknown_pairs]}")
                continue
        except Exception:
            pass

        # Try normalization pass first (deterministic quick wins)
        try:
            nrc, nout, nerr = _run([AUTOMATOR, 'normalize-ir', workflow_path])
            if nrc == 0 and '"OK"' in (nout.strip()):
                # A change was applied; loop to validate/dry-run again
                print(f"[patch {i}] normalize-ir applied; re-validating")
                ir, wf_text = _read_ir(workflow_path)
                continue
        except Exception:
            pass

        # Compose patch request and get candidate patch
        ir, wf_text = _read_ir(workflow_path)
        workflow_text = Path(workflow_path).read_text(encoding="utf-8")
        model_candidates = [m for m in [args.model, os.environ.get('PATCH_MODEL', ''), 'openrouter/meta-llama/llama-3.3-70b-instruct:free'] if m]
        candidate_patches: List[List[Dict[str, Any]]] = []
        seen_serialized: Set[str] = set()
        # N-version generation: up to 3 models x 2 attempts each
        for m in model_candidates:
            for _ in range(2):
                # First try node-targeted single-op if we can extract a focus prefix
                focus_prefix = _extract_focus_prefix(ir or {}, last_errors)
                cand: List[Dict[str, Any]] | None = None
                if focus_prefix:
                    cand = _llm_propose_patch_jsonschema_targeted(goal_md_text, workflow_text, last_errors, focus_prefix, args.timeout, m)
                if not (isinstance(cand, list) and cand):
                    cand = _llm_propose_patch_jsonschema(goal_md_text, workflow_text, last_errors, allowed_actions_human, catalog_text, args.timeout, m)
                if isinstance(cand, list) and cand:
                    key = json.dumps(cand, sort_keys=True)
                    if key not in seen_serialized:
                        seen_serialized.add(key)
                        candidate_patches.append(cand)
        if not candidate_patches:
            print(f"[patch {i}] LLM did not return a usable patch; retrying...")
            time.sleep(1)
            continue

        # Guardrails on patch
        # Rank candidates and pick best
        scored: List[Tuple[int, int, List[Dict[str, Any]], str]] = []
        tmp_base = os.path.join(ROOT, 'runs', f'_refine_{int(time.time())}_{i}')
        Path(os.path.dirname(tmp_base)).mkdir(parents=True, exist_ok=True)
        # Establish baseline validator error count from last_errors if available
        baseline_errs = _error_count(last_errors)
        for j, ops in enumerate(candidate_patches):
            if len(ops) > 50:
                continue
            if not _patch_paths_allowed(ops):
                continue
            ok_patch, perr = _validate_patch_ops(ops)
            if not ok_patch:
                continue
            ok_schema, s_err = _schema_validate_patch_ops(ops)
            if not ok_schema:
                continue
            score, reason, cand_errs = _score_patch(ir or {}, ops, f"{tmp_base}_{j}.yaml", baseline_errs)
            scored.append((score, j, ops, reason))
        # cleanup temps
        for _, j, _, _ in scored:
            try:
                os.remove(f"{tmp_base}_{j}.yaml")
            except Exception:
                pass
        if not scored:
            print(f"[patch {i}] no candidate patches passed basic checks; retrying...")
            time.sleep(1)
            continue
        scored.sort(reverse=True)
        best_score, _, best_ops, reason = scored[0]
        if best_score <= 0:
            print(f"[patch {i}] best candidate scored {best_score} ({reason}); retrying...")
            time.sleep(1)
            continue
        # Apply best candidate and persist
        applied, err = _apply_patch(ir or {}, best_ops)
        if not isinstance(applied, dict):
            print(f"[patch {i}] failed to apply best candidate: {err[:200]}")
            continue
        _write_ir(workflow_path, applied)
        # Post-apply normalization to enforce $ref and key fixes
        try:
            nrc2, nout2, nerr2 = _run([AUTOMATOR, 'normalize-ir', workflow_path])
            if nrc2 == 0 and '"OK"' in (nout2.strip()):
                print(f"[patch {i}] normalized after apply")
        except Exception:
            pass
        print(f"[patch {i}] patch applied successfully (score={best_score})")
        continue

    print("FAILED: Max iterations reached without success")


if __name__ == "__main__":
    main()
