#!/usr/bin/env python3
import argparse
import json
import os
import sys
import math
import random
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(__file__))
PARENT = os.path.dirname(ROOT)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

from automator.tools.schema_agent import llm_complete  # type: ignore

DEFAULT_MODEL = os.environ.get('JUDGE_MODEL', 'openrouter/meta-llama/llama-3.3-70b-instruct:free')

SYSTEM = (
    "You are a strict JSON judge. Output STRICT JSON only.\n"
    "Given a mission and two proposals, decide which better advances the mission.\n"
    "Return: {winner: ""A""|""B"", rationale: string}."
)

PROMPT = (
    "{system}\n\nMISSION:\n{mission}\n\nPROPOSAL_A:\n{a}\n\nPROPOSAL_B:\n{b}\n\nAnswer with JSON only."
)


def judge_pair(a: Dict[str, Any], b: Dict[str, Any], mission: str, model: str = DEFAULT_MODEL, timeout: int = 120) -> Tuple[str, str]:
    pa = json.dumps(a, ensure_ascii=False)
    pb = json.dumps(b, ensure_ascii=False)
    prompt = PROMPT.format(system=SYSTEM, mission=mission, a=pa, b=pb)
    out = llm_complete(model, prompt, timeout)
    try:
        start = out.find('{'); end = out.rfind('}')
        data = json.loads(out[start:end+1]) if start >= 0 and end > start else {}
        winner = str(data.get('winner') or '').upper()
        rationale = str(data.get('rationale') or '')
        if winner not in {'A','B'}:
            return 'A', rationale
        return winner, rationale
    except Exception:
        return 'A', ''


def elo(scores: Dict[int, float], i: int, j: int, winner: int, k: float = 16.0) -> None:
    ra, rb = scores[i], scores[j]
    ea = 1.0 / (1.0 + math.pow(10, (rb - ra) / 400.0))
    eb = 1.0 - ea
    sa, sb = (1.0, 0.0) if winner == i else (0.0, 1.0)
    scores[i] = ra + k * (sa - ea)
    scores[j] = rb + k * (sb - eb)


def rank_items(items: List[Dict[str, Any]], mission: str, rounds: int = 10) -> List[Tuple[int, float]]:
    n = len(items)
    if n <= 1:
        return [(i, 1000.0) for i in range(n)]
    scores = {i: 1000.0 for i in range(n)}
    for _ in range(rounds):
        i, j = random.sample(range(n), 2)
        # double-pass to reduce position bias
        w1, _ = judge_pair(items[i], items[j], mission)
        w2, _ = judge_pair(items[j], items[i], mission)
        # map back to index winner
        votes = []
        votes.append(i if w1 == 'A' else j)
        votes.append(j if w2 == 'A' else i)
        winner = max(set(votes), key=votes.count)
        elo(scores, i, j, winner)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


def main() -> None:
    ap = argparse.ArgumentParser(description='Rank proposals using LLM judge with Elo')
    ap.add_argument('--kind', choices=['actions','workflows'], required=True)
    ap.add_argument('--input-json', required=True, help='Path to JSON array of proposals')
    ap.add_argument('--mission-file', default=os.path.join(os.path.dirname(ROOT), '.automator', 'mission.md'))
    ap.add_argument('--rounds', type=int, default=10)
    args = ap.parse_args()

    items: List[Dict[str, Any]] = json.loads(Path(args.input_json).read_text(encoding='utf-8'))
    mission = ''
    try:
        mission = Path(args.mission_file).read_text(encoding='utf-8')[:4000]
    except Exception:
        mission = ''
    order = rank_items(items, mission, rounds=args.rounds)
    ranked = [{"idx": i, "score": s, "item": items[i]} for i, s in order]
    print(json.dumps({"ranked": ranked}))


if __name__ == '__main__':
    main()
