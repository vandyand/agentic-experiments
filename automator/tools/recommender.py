#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
PARENT = os.path.dirname(ROOT)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)
AUTOMATOR = os.path.join(ROOT, 'automator')
REVIEWER = os.path.join(ROOT, 'tools', 'reviewer_agent.py')
REGISTRY_DIR = os.path.join(ROOT, 'registry')
EXAMPLES_DIR = os.path.join(ROOT, 'examples')
RUNS_DIR = os.path.join(ROOT, 'runs')
BACKLOG_DIR = os.path.join(ROOT, 'backlog')
BACKLOG_ACTIONS = os.path.join(BACKLOG_DIR, 'actions.jsonl')
BACKLOG_WORKFLOWS = os.path.join(BACKLOG_DIR, 'workflows.jsonl')
HISTORY_FILE = os.path.join(BACKLOG_DIR, 'recommendations_history.jsonl')


def ensure_backlog() -> None:
    os.makedirs(BACKLOG_DIR, exist_ok=True)
    Path(BACKLOG_ACTIONS).touch(exist_ok=True)
    Path(BACKLOG_WORKFLOWS).touch(exist_ok=True)
    Path(HISTORY_FILE).touch(exist_ok=True)


def llm_complete_json(prompt: str, timeout: int = 180) -> Dict[str, Any]:
    # Use aider-based call like schema_agent
    from automator.tools.schema_agent import llm_complete  # type: ignore
    out = llm_complete(os.environ.get('RECOMMENDER_MODEL', 'openrouter/meta-llama/llama-3.3-70b-instruct:free'), prompt, timeout)
    try:
        start = out.find('{')
        end = out.rfind('}')
        return json.loads(out[start:end+1]) if start >= 0 and end > start else {}
    except Exception:
        return {}


def summarize_registry() -> List[str]:
    items: List[str] = []
    for name in os.listdir(REGISTRY_DIR):
        if not name.endswith('.json'):
            continue
        try:
            doc = json.loads(Path(REGISTRY_DIR, name).read_text(encoding='utf-8'))
            plugin = doc.get('name')
            versions = doc.get('versions') or {}
            for action, ver_map in versions.items():
                for ver in ver_map.keys():
                    items.append(f"{plugin}.{action}:{ver}")
        except Exception:
            continue
    return sorted(items)


def summarize_examples() -> List[str]:
    files: List[str] = []
    for ext in ('*.yaml','*.yml','*.json'):
        files.extend([str(p) for p in Path(EXAMPLES_DIR).glob(ext)])
    return sorted(files)


def summarize_recent_errors() -> List[str]:
    messages: List[str] = []
    for p in Path(RUNS_DIR).glob('**/events.jsonl'):
        try:
            for ln in Path(p).read_text(encoding='utf-8').splitlines():
                if 'node.error' in ln:
                    messages.append(ln)
        except Exception:
            continue
    return messages[-50:]


def load_history_names(limit: int = 200) -> List[str]:
    names: List[str] = []
    try:
        lines = Path(HISTORY_FILE).read_text(encoding='utf-8').splitlines()
        for ln in lines[-limit:]:
            try:
                obj = json.loads(ln)
            except Exception:
                continue
            for a in obj.get('actions') or []:
                names.append(f"{a.get('plugin')}.{a.get('action')}:{a.get('version','v1')}")
            for w in obj.get('workflows') or []:
                names.append(str(w.get('name')))
    except Exception:
        pass
    return names


def append_history(record: Dict[str, Any]) -> None:
    try:
        with open(HISTORY_FILE, 'a', encoding='utf-8') as f:
            f.write(json.dumps(record) + "\n")
    except Exception:
        pass


SYSTEM = (
    "You are a senior product/automation strategist. Output STRICT JSON only.\n"
    "Given the project context, propose next actions and workflows to implement that maximize capability growth.\n"
    "Return keys: actions (list of {plugin, action, version, rationale}), workflows (list of {name, goal, rationale})."
)


def build_prompt() -> str:
    reg = "\n".join(summarize_registry()[:200])
    ex = "\n".join(summarize_examples()[:200])
    errs = "\n".join(summarize_recent_errors())
    return (
        f"{SYSTEM}\n\n"
        f"REGISTRY:\n{reg}\n\n"
        f"EXAMPLES:\n{ex}\n\n"
        f"RECENT_ERRORS:\n{errs[:4000]}\n\n"
        f"Constraints: Prefer small, testable steps; rely on existing plugins first; avoid external state."
    )


def enqueue_actions(items: List[Dict[str, Any]]) -> int:
    ensure_backlog()
    from time import time, gmtime, strftime
    n = 0
    # Load existing registry triplets and backlog triplets to avoid duplicates
    existing = set()
    for name in os.listdir(REGISTRY_DIR):
        if name.endswith('.json'):
            try:
                base = name[:-5]  # strip .json
                plugin, action, version = base.rsplit('.', 2)
                existing.add((plugin, action, version))
            except Exception:
                pass
    backlog_trips = set()
    try:
        for ln in Path(BACKLOG_ACTIONS).read_text(encoding='utf-8').splitlines():
            try:
                it = json.loads(ln)
                backlog_trips.add((it.get('plugin'), it.get('action'), it.get('version') or 'v1'))
            except Exception:
                continue
    except Exception:
        pass
    with open(BACKLOG_ACTIONS, 'a', encoding='utf-8') as f:
        for it in items or []:
            if not it.get('plugin') or not it.get('action'):
                continue
            trip = (it['plugin'], it['action'], it.get('version') or 'v1')
            if trip in existing or trip in backlog_trips:
                continue
            entry = {
                'id': int(time() * 1000),
                'plugin': it['plugin'],
                'action': it['action'],
                'version': it.get('version') or 'v1',
                'title': f"Proposed action {it['plugin']}.{it['action']}",
                'rationale': it.get('rationale') or 'LLM recommended',
                'status': 'queued',
                'proposedBy': 'recommender',
                'createdAt': strftime('%Y-%m-%dT%H:%M:%SZ', gmtime()),
                'inputSchema': {"type": "object", "additionalProperties": True},
                'outputSchema': {"type": "object", "additionalProperties": True},
            }
            f.write(json.dumps(entry) + "\n")
            n += 1
    return n


def enqueue_workflows(items: List[Dict[str, Any]]) -> int:
    ensure_backlog()
    from time import time, gmtime, strftime
    n = 0
    existing_names = set()
    try:
        for ln in Path(BACKLOG_WORKFLOWS).read_text(encoding='utf-8').splitlines():
            try:
                it = json.loads(ln)
                existing_names.add(it.get('name'))
            except Exception:
                continue
    except Exception:
        pass
    with open(BACKLOG_WORKFLOWS, 'a', encoding='utf-8') as f:
        for it in items or []:
            if not it.get('name') or not it.get('goal'):
                continue
            if it['name'] in existing_names:
                continue
            entry = {
                'id': int(time() * 1000),
                'name': it['name'],
                'goal': it['goal'],
                'rationale': it.get('rationale') or 'LLM recommended',
                'status': 'queued',
                'proposedBy': 'recommender',
                'createdAt': strftime('%Y-%m-%dT%H:%M:%SZ', gmtime()),
            }
            f.write(json.dumps(entry) + "\n")
            n += 1
    return n


def _call_reviewer(ctx_path: Path, model_env: Dict[str, str] | None = None, timeout: int = 240) -> Dict[str, Any]:
    import subprocess
    env = os.environ.copy()
    if model_env:
        env.update(model_env)
    p = subprocess.run([AUTOMATOR, 'reviewer', '--input-json', str(ctx_path)], cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=env)
    fixed_text = (p.stdout or p.stderr or '').strip()
    try:
        return json.loads(fixed_text) if fixed_text.startswith('{') else {}
    except Exception:
        return {}


def main() -> None:
    ap = argparse.ArgumentParser(description='Recommend next actions and workflows, enqueue to backlog')
    ap.add_argument('--max-actions', type=int, default=5)
    ap.add_argument('--max-workflows', type=int, default=3)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--brainstorm-only', action='store_true', help='Only run brainstorm + review + ranking; do not enqueue')
    ap.add_argument('--theme', help='Optional theme to guide proposals (e.g., CSV transforms)')
    args = ap.parse_args()

    # Try LLM; fallback to heuristic roadmapper-like
    # Incorporate optional theme into base prompt indirectly via reviewer (later) and brainstorm (if needed)
    data = llm_complete_json(build_prompt()) if (os.environ.get('OPENROUTER_API_KEY') or os.environ.get('OPENAI_API_KEY')) else {}
    actions = data.get('actions') if isinstance(data, dict) else None
    workflows = data.get('workflows') if isinstance(data, dict) else None

    # Reviewer loop to enforce completeness and dedupe
    # Build context for reviewer
    registry_list = summarize_registry()
    backlog_actions = []
    try:
        backlog_actions = [json.loads(ln) for ln in Path(BACKLOG_ACTIONS).read_text(encoding='utf-8').splitlines() if ln.strip()]
    except Exception:
        pass
    backlog_workflows = []
    try:
        backlog_workflows = [json.loads(ln) for ln in Path(BACKLOG_WORKFLOWS).read_text(encoding='utf-8').splitlines() if ln.strip()]
    except Exception:
        pass
    proposals = {"actions": actions or [], "workflows": workflows or [], "theme": args.theme or ""}
    ctx = {
        "proposals": proposals,
        "registry": registry_list,
        "backlog_actions": backlog_actions,
        "backlog_workflows": backlog_workflows,
        "history": load_history_names(),
    }
    # Write temp input and call reviewer with retry/backoff
    tmp = Path(RUNS_DIR) / f"recommender_{os.getpid()}_input.json"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(ctx, indent=2), encoding='utf-8')
    tries = 3
    backoff = 1.0
    for i in range(tries):
        fixed = _call_reviewer(tmp)
        if isinstance(fixed, dict) and (fixed.get('actions') or fixed.get('workflows')):
            proposals = fixed
            break
        time_sleep = backoff * (2 ** i)
        import time as _t
        _t.sleep(time_sleep)
    actions = proposals.get('actions') or []
    workflows = proposals.get('workflows') or []

    # If still empty OR --brainstorm-only, brainstorm new proposals guided by mission and optional theme
    if args.brainstorm_only or (not actions and not workflows):
        mission_text = ''
        try:
            mission_text = Path(os.path.join(os.path.dirname(ROOT), '.automator', 'mission.md')).read_text(encoding='utf-8')[:4000]
        except Exception:
            mission_text = ''
        brainstorm_prompt = (
            "You are a JSON-only ideation agent. Output STRICT JSON with keys actions and workflows.\n"
            "Propose 3-6 new high-impact, testable items that advance the mission.\n"
            f"MISSION:\n{mission_text}\n"
            f"THEME:\n{(args.theme or '').strip()}\n\n"
            "Each action must include: plugin, action, version (v1), rationale, testability, acceptanceCriteria (array).\n"
            "Each workflow must include: name, goal, rationale, testability, acceptanceCriteria (array).\n"
            "Return ONLY JSON. Start with '{' and end with '}'.\n\n"
            "Examples (format only, not content):\n"
            "{""actions"": [{""plugin"": ""plugin.transform"", ""action"": ""csv_to_json"", ""version"": ""v1"", ""rationale"": ""Convert CSV to JSON"", ""testability"": ""Provide sample CSV and check JSON length > 0"", ""acceptanceCriteria"": [""Schema valid"", ""Dry-run passes""]}],\n"
            " ""workflows"": [{""name"": ""csv_ingest_to_file"", ""goal"": ""Read CSV and write JSON file"", ""rationale"": ""Basic ingestion"", ""testability"": ""Dry-run writes content"", ""acceptanceCriteria"": [""Write succeeds""]}]}"
        )
        ideation = {}
        for _ in range(2):
            try:
                ideation = llm_complete_json(brainstorm_prompt, timeout=180)
                if isinstance(ideation, dict) and (ideation.get('actions') or ideation.get('workflows')):
                    break
            except Exception:
                continue
        actions = ideation.get('actions') if isinstance(ideation, dict) else None
        workflows = ideation.get('workflows') if isinstance(ideation, dict) else None
        proposals = {"actions": actions or [], "workflows": workflows or [], "theme": args.theme or ""}
        tmp.write_text(json.dumps({**ctx, "proposals": proposals}, indent=2), encoding='utf-8')
        fixed2 = _call_reviewer(tmp)
        if isinstance(fixed2, dict) and (fixed2.get('actions') or fixed2.get('workflows')):
            proposals = fixed2
            actions = proposals.get('actions') or []
            workflows = proposals.get('workflows') or []

    # Optional ranking via judge-ranker if mission file exists and we have multiple items
    mission_file = os.path.join(os.path.dirname(ROOT), '.automator', 'mission.md')
    def _rank(kind: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not os.path.exists(mission_file) or len(items) <= 1:
            return items
        tmp_in = Path(RUNS_DIR) / f"rank_{kind}_{os.getpid()}.json"
        tmp_in.write_text(json.dumps(items), encoding='utf-8')
        import subprocess
        p = subprocess.run([AUTOMATOR, 'judge-ranker', '--kind', kind, '--input-json', str(tmp_in), '--mission-file', mission_file, '--rounds', '8'], cwd=ROOT, capture_output=True, text=True)
        txt = (p.stdout or p.stderr or '').strip()
        try:
            data = json.loads(txt)
            ranked = [e['item'] for e in data.get('ranked') or []]
            return ranked if ranked else items
        except Exception:
            return items

    # Optional novelty filter via similarity-agent (drop items too similar to history)
    def _novel(items: List[Dict[str, Any]], kind: str, hist_names: List[str], thresh: float = 0.9, max_checks: int = 30) -> List[Dict[str, Any]]:
        if not items or not hist_names:
            return items
        kept: List[Dict[str, Any]] = []
        from tempfile import NamedTemporaryFile
        import subprocess
        checks = 0
        for it in items:
            if checks >= max_checks:
                kept.append(it)
                continue
            # Compare against last N history names as lightweight novelty proxy
            sim_hit = False
            for name in hist_names[-10:]:
                with NamedTemporaryFile('w', delete=False, suffix='.json') as fa, NamedTemporaryFile('w', delete=False, suffix='.json') as fb:
                    if kind == 'actions':
                        a_obj = {"plugin": it.get('plugin'), "action": it.get('action'), "version": it.get('version'), "rationale": it.get('rationale')}
                    else:
                        a_obj = {"name": it.get('name'), "goal": it.get('goal'), "rationale": it.get('rationale')}
                    b_obj = {"name": name}
                    fa.write(json.dumps(a_obj)); fb.write(json.dumps(b_obj))
                    fa.flush(); fb.flush()
                    p = subprocess.run([AUTOMATOR, 'similarity-agent', '--a', fa.name, '--b', fb.name], cwd=ROOT, capture_output=True, text=True)
                    txt = (p.stdout or p.stderr or '').strip()
                    try:
                        data = json.loads(txt)
                        score = float(data.get('score') or 0.0)
                    except Exception:
                        score = 0.0
                checks += 1
                if score >= thresh:
                    sim_hit = True
                    break
            if not sim_hit:
                kept.append(it)
        return kept

    actions = _novel(actions if isinstance(actions, list) else [], 'actions', load_history_names())
    workflows = _novel(workflows if isinstance(workflows, list) else [], 'workflows', load_history_names())

    # Workflows-first mode: focus on workflows; do not enqueue actions here
    ranked_actions = []
    ranked_workflows = _rank('workflows', workflows)

    plan = {"actions": ranked_actions[:args.max_actions],
            "workflows": ranked_workflows[:args.max_workflows]}
    if args.dry_run or args.brainstorm_only:
        if not plan["actions"] and not plan["workflows"]:
            print(json.dumps({"dry_run": True, "error": "empty_plan"}))
            return
        print(json.dumps({"dry_run": True, "plan": plan}))
        return
    if not plan["actions"] and not plan["workflows"]:
        print(json.dumps({"error": "empty_plan"}))
        raise SystemExit(3)
    enq_a = 0  # actions are purpose-driven by workflows; do not enqueue here
    enq_w = enqueue_workflows(plan["workflows"])
    append_history(plan)
    print(json.dumps({'enqueued_actions': enq_a, 'enqueued_workflows': enq_w}))


if __name__ == '__main__':
    main()
