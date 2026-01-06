#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
AUTOMATOR = os.path.join(ROOT, "automator")

FREE_MODEL = "openrouter/meta-llama/llama-3.3-70b-instruct:free"


def run_cmd(cmd: list, timeout: int = 900) -> Tuple[int, str, str]:
    import subprocess
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def synthesize_schemas(desc: str, model: str, max_tries: int = 3, log_dir: Path | None = None) -> Dict[str, Any]:
    for i in range(1, max_tries + 1):
        print(f"[schema] try {i}/{max_tries} model={model}")
        rc, out, err = run_cmd([AUTOMATOR, "schema-agent", "--model", model, "--desc", desc], timeout=180)
        text = (out + err).strip()
        if log_dir:
            (log_dir / f"schema_try_{i}.out").write_text(text, encoding="utf-8")
        try:
            start = text.find("{")
            end = text.rfind("}")
            data = json.loads(text[start:end+1]) if start >= 0 and end > start else {}
        except Exception:
            data = {}
        input_schema = data.get("inputSchema") if isinstance(data, dict) else None
        output_schema = data.get("outputSchema") if isinstance(data, dict) else None
        if isinstance(input_schema, dict) and isinstance(output_schema, dict):
            return {"inputSchema": input_schema, "outputSchema": output_schema}
        time.sleep(0.5)
    print("[schema] fallback to permissive defaults")
    return {
        "inputSchema": {"type": "object", "additionalProperties": True},
        "outputSchema": {"type": "object", "additionalProperties": True},
    }


def implement_action(plugin: str, action: str, version: str, schemas: Dict[str, Any], model: str, max_iters: int = 5, log_dir: Path | None = None, engine: str = "aider") -> bool:
    print(f"[implement] scaffold + implement {plugin}.{action}:{version} with model={model} engine={engine}")
    cmd = [
        AUTOMATOR,
        "implement-action" if engine == "aider" else "implement-action-cursor",
        plugin,
        action,
        "--version",
        version,
        "--model",
        model,
        "--schema-json",
        json.dumps(schemas),
    ]
    if engine == "aider":
        cmd += ["--max-iters", str(max_iters)]
    rc, out, err = run_cmd(cmd, timeout=1800)
    if log_dir:
        (log_dir / "implement.out").write_text(out + err, encoding="utf-8")
    return rc == 0


def process_backlog(model: str, max_iters: int, engine: str) -> None:
    print("[autosynth] processing backlog queued actions...")
    # Load queued items
    backlog_path = Path(ROOT) / "backlog" / "actions.jsonl"
    if not backlog_path.exists():
        print("[autosynth] No backlog file found.")
        return
    items = []
    for line in backlog_path.read_text(encoding="utf-8").splitlines():
        try:
            items.append(json.loads(line))
        except Exception:
            continue
    # Retry failed items proposed by automated systems (dsl-compile/refine)
    queued = [
        i for i in items
        if i.get("status") in ("queued", "failed") and (i.get("proposedBy") in ("dsl-compile", "refine"))
    ]
    if not queued:
        print("[autosynth] No queued backlog items.")
        return
    def _mark_failure(item_id: int, reason: str, logs_dir: Path | None = None) -> None:
        # Update backlog entry with failureReason
        p = Path(ROOT) / "backlog" / "actions.jsonl"
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
            updated: list[str] = []
            for ln in lines:
                try:
                    obj = json.loads(ln)
                except Exception:
                    updated.append(ln)
                    continue
                if obj.get("id") == item_id:
                    obj["status"] = "failed"
                    obj["failureReason"] = reason[:500]
                    if logs_dir:
                        obj["logsDir"] = str(logs_dir)
                updated.append(json.dumps(obj))
            p.write_text("\n".join(updated) + "\n", encoding="utf-8")
        except Exception:
            pass

    for it in queued:
        run_dir = Path(ROOT) / "runs" / f"autosynth_{it['id']}"
        run_dir.mkdir(parents=True, exist_ok=True)
        item_id = it["id"]
        plugin = it.get("plugin") or "plugin.transform"
        action = it.get("action") or f"auto_{item_id}"
        version = it.get("version") or "v1"
        desc = it.get("rationale") or it.get("title") or f"Implement {plugin}.{action}"
        print(f"[autosynth] item {item_id}: {plugin}.{action}:{version}")
        # Skip only if implemented (registry + handler without NotImplementedError)
        reg_path = Path(ROOT) / 'registry' / f"{plugin}.{action}.{version}.json"
        handler_path = Path(ROOT) / 'actions' / f"{plugin.replace('.', '_')}_{action}_{version}.py"
        if reg_path.exists() and handler_path.exists():
            try:
                txt = handler_path.read_text(encoding='utf-8')
                if 'NotImplementedError' not in txt:
                    print(f"[autosynth] skip {plugin}.{action}:{version} (already implemented)")
                    continue
            except Exception:
                pass
        # synthesize schemas
        schemas = synthesize_schemas(desc, model, log_dir=run_dir)
        (run_dir / "schemas.json").write_text(json.dumps(schemas, indent=2), encoding="utf-8")
        ok = implement_action(plugin, action, version, schemas, model, max_iters=max_iters, log_dir=run_dir, engine=engine)
        # Update status via implement-all (scaffolder) as a simple marker, else mark failure for transparency
        if ok:
            run_cmd([AUTOMATOR, "backlog-actions", "implement-all"])  # marks queued->done for scaffolded ones
        else:
            # Read aider log tail if available
            reason = "implement_action did not reach success within max iters"
            try:
                log_text = (run_dir / "implement.out").read_text(encoding="utf-8")
                tail = "\n".join(log_text.strip().splitlines()[-20:])
                if tail:
                    reason = (reason + ":\n" + tail)[:2000]
            except Exception:
                pass
            _mark_failure(item_id, reason, logs_dir=run_dir)
        print(f"[autosynth] item {item_id} result: {'OK' if ok else 'FAIL'} (logs: {run_dir})")


def main() -> None:
    ap = argparse.ArgumentParser(description="Automate action synthesis end-to-end (schemas + implementation)")
    ap.add_argument("--desc", help="Natural language description of the desired action")
    ap.add_argument("--plugin", default="plugin.transform")
    ap.add_argument("--action", help="Action name (if omitted, inferred from desc)")
    ap.add_argument("--version", default="v1")
    ap.add_argument("--model", default=FREE_MODEL)
    ap.add_argument("--max-iters", type=int, default=5)
    ap.add_argument("--from-backlog", action="store_true", help="Process all queued backlog items")
    ap.add_argument("--engine", choices=["aider", "cursor"], default="aider")
    args = ap.parse_args()

    if args.from_backlog:
        if not (os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")):
            print("[autosynth] WARNING: OPENROUTER_API_KEY/OPENAI_API_KEY not set; LLM calls will likely fail or fallback.")
        process_backlog(args.model, args.max_iters, args.engine)
        return

    if not args.desc:
        print("--desc is required when not using --from-backlog")
        raise SystemExit(2)

    # Derive action name if missing
    action = args.action
    if not action:
        import re
        slug = re.sub(r"[^a-z0-9]+", "_", args.desc.lower()).strip("_")
        action = slug[:24] or f"auto_{int(time.time())}"

    run_dir = Path(ROOT) / "runs" / f"autosynth_{int(time.time())}"
    run_dir.mkdir(parents=True, exist_ok=True)
    schemas = synthesize_schemas(args.desc, args.model, log_dir=run_dir)
    (run_dir / "schemas.json").write_text(json.dumps(schemas, indent=2), encoding="utf-8")
    ok = implement_action(args.plugin, action, args.version, schemas, args.model, max_iters=args.max_iters, log_dir=run_dir, engine=args.engine)
    print(("AUTO_SYNTH_OK" if ok else "AUTO_SYNTH_FAIL") + f" (logs: {run_dir})")
    raise SystemExit(0 if ok else 3)


if __name__ == "__main__":
    main()
