#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(__file__))

try:
    from automator.tools.dsl_compiler import compile_with_llm, precheck_ir, IR_SCHEMA_PATH  # type: ignore
    from automator.tools.validator import load_registry as _load_registry  # type: ignore
except Exception:
    compile_with_llm = None  # type: ignore

try:
    from automator.tools.judge_ranker import judge_best  # hypothetical; fall back below
except Exception:
    judge_best = None  # type: ignore


def fallback_judge(candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
    # Simple heuristic: pick the IR with more nodes that still passes precheck
    best = None
    best_nodes = -1
    for c in candidates:
        try:
            n = len(c.get('nodes') or [])
        except Exception:
            n = 0
        if n > best_nodes:
            best = c
            best_nodes = n
    return best or (candidates[0] if candidates else {})


def main() -> None:
    ap = argparse.ArgumentParser(description='N-version compile for DSL with precheck and ranking')
    ap.add_argument('--dsl-file', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--n', type=int, default=3)
    ap.add_argument('--format', choices=['yaml','json'], default='yaml')
    args = ap.parse_args()

    dsl_text = Path(args.dsl_file).read_text(encoding='utf-8')
    candidates: List[Dict[str, Any]] = []
    for _ in range(max(1, args.n)):
        ir = compile_with_llm(dsl_text) if compile_with_llm else {}
        if isinstance(ir, dict) and ir:
            candidates.append(ir)
    if not candidates:
        print('{"error":"compile_failed"}')
        raise SystemExit(3)

    ir_schema = json.loads(Path(IR_SCHEMA_PATH).read_text(encoding='utf-8'))
    registry = _load_registry(os.path.join(ROOT, 'registry'))
    valid: List[Dict[str, Any]] = []
    for ir in candidates:
        chk = precheck_ir(ir, registry, ir_schema)
        if chk.get('ok'):
            valid.append(ir)
    if not valid:
        print('{"error":"precheck_failed"}')
        raise SystemExit(4)

    pick = judge_best(valid) if judge_best else fallback_judge(valid)

    # Write output
    try:
        import yaml  # type: ignore
        if args.format == 'yaml':
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(yaml.safe_dump(pick, sort_keys=False), encoding='utf-8')
        else:
            Path(args.out).write_text(json.dumps(pick, indent=2), encoding='utf-8')
    except Exception:
        Path(args.out).write_text(json.dumps(pick, indent=2), encoding='utf-8')
    print(json.dumps({'ok': True, 'ir_path': args.out}))


if __name__ == '__main__':
    main()
