#!/usr/bin/env python3
import argparse
import os
import json
import re
import subprocess
from datetime import datetime, timezone
from typing import List, Tuple
try:
    import yaml  # type: ignore
except Exception:
    yaml = None

ROOT = os.path.dirname(__file__)
EXAMPLES_DIR = os.path.join(ROOT, 'examples')


def iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def slugify(name: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-zA-Z0-9-_]+", "-", name.strip())
    s = re.sub(r"-+", "-", s).strip('-').lower()
    if not s:
        s = "process"
    return s[:max_len]


def generate_echo_write_ir(goal: str, output_text_path: str) -> dict:
    name = slugify(goal or 'echo')
    ir = {
        "kind": "process",
        "version": "1",
        "metadata": {
            "name": name,
            "createdAt": iso_now(),
            "risk": "low",
            "principal": {"id": "system:planner", "permissions": ["write:fs"]},
            "termination": {"maxNodes": 5, "maxRuntimeMs": 10000, "warnAtPct": 80},
        },
        "nodes": [
            {
                "id": "produce",
                "actionRef": "plugin.core.echo",
                "schemaVersion": "v1",
                "input": {"message": goal},
            },
            {
                "id": "write",
                "actionRef": "plugin.files.write",
                "schemaVersion": "v1",
                "dependsOn": ["produce"],
                "input": {
                    "path": output_text_path,
                    "content": {"$ref": "$.nodes.produce.output.message"},
                    "overwrite": True,
                },
            },
        ],
    }
    return ir


def write_ir(ir: dict, path: str, fmt: str) -> None:
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    if fmt == 'yaml':
        if yaml is None:
            # Fallback to JSON if PyYAML is unavailable
            with open(path, 'w') as f:
                json.dump(ir, f, indent=2)
            return
        with open(path, 'w') as f:
            yaml.safe_dump(ir, f, sort_keys=False)
    else:
        with open(path, 'w') as f:
            json.dump(ir, f, indent=2)


# -----------------------------
# Interactive planning (Ollama)
# -----------------------------

INTERVIEWER_SYSTEM = (
    "You are a senior product interviewer. Ask short, targeted questions to collect "
    "requirements for a SMALL, testable automation workflow.\n"
    "Rules:\n"
    "- One concise question at a time.\n"
    "- Avoid code or shell.\n"
    "- Elicit Acceptance Criteria, Constraints, Non-goals, simple test ideas.\n"
    "- Stop when the user says 'done' or answers indicate sufficient detail.\n"
)

GENERATOR_SYSTEM = (
    "You are a goal document generator. Given a conversation transcript between an interviewer "
    "and a user, produce a concise markdown goal document for a small automation workflow.\n"
    "Write minimal content that enables deterministic development and testing.\n"
    "Sections required: Problem, Acceptance Criteria (bullets), Constraints, Risks, Non-goals, Initial Tests.\n"
    "Return ONLY the markdown with those sections."
)


def ollama_run(model: str, prompt: str, timeout_sec: int = 60) -> str:
    try:
        proc = subprocess.run(
            ["ollama", "run", model, prompt],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return "[timeout]"
    if proc.returncode != 0:
        # Bubble stderr to output for operator visibility
        return (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    return (proc.stdout or "").strip()


def run_interview_ollama(model: str, max_turns: int) -> List[Tuple[str, str]]:
    transcript: List[Tuple[str, str]] = []  # (speaker, text)

    # First question
    kickoff = (
        INTERVIEWER_SYSTEM
        + "\n\nYou will ask the first question now. Output only the question."
    )
    ai_first = ollama_run(model, kickoff)
    print(f"AI: {ai_first}")
    transcript.append(("assistant", ai_first))

    for _ in range(max_turns):
        try:
            user = input("You: ").strip()
        except EOFError:
            user = "done"
        if user.lower() in {"/done", "done", "finish", "exit"}:
            print("[planner] Ending interview.")
            break
        transcript.append(("user", user))

        # Build prompt with system + transcript + instruction for next question
        convo_lines = [f"{speaker.upper()}: {text}" for speaker, text in transcript]
        convo = "\n".join(convo_lines)
        prompt = (
            INTERVIEWER_SYSTEM
            + "\n\nTRANSCRIPT:\n"
            + convo
            + "\n\nASSISTANT: Ask the next single, concise question only."
        )
        ai = ollama_run(model, prompt)
        print(f"AI: {ai}")
        transcript.append(("assistant", ai))

        # Heuristic stopping cue
        if "enough information" in ai.lower() and "generate" in ai.lower():
            confirm = input("[planner] The AI believes it has enough. Type 'done' to proceed or Enter to continue: ")
            if confirm.strip().lower() == "done":
                break

    return transcript


def synthesize_goal_md_ollama(model: str, transcript: List[Tuple[str, str]]) -> str:
    convo_lines = [f"{speaker.upper()}: {text}" for speaker, text in transcript]
    transcript_text = "\n".join(convo_lines)
    prompt = (
        GENERATOR_SYSTEM
        + "\n\nCreate the goal document from this transcript. Return ONLY the markdown.\n\n"
        + transcript_text
    )
    md = ollama_run(model, prompt, timeout_sec=90)
    return md.strip()


def write_goal_files(goal_md: str) -> str:
    goals_dir = os.path.join(os.getcwd(), ".automator", "goals")
    os.makedirs(goals_dir, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    numbered = os.path.join(goals_dir, f"{ts}.md")
    latest = os.path.join(goals_dir, "latest.md")
    with open(numbered, "w", encoding="utf-8") as f:
        f.write(goal_md)
    with open(latest, "w", encoding="utf-8") as f:
        f.write(goal_md)
    return latest


def extract_problem_summary(goal_md: str, fallback: str) -> str:
    lines = goal_md.splitlines()
    # Find a 'Problem' section and capture until the next section heading
    start_idx = None
    for i, ln in enumerate(lines):
        if re.match(r"^\s*#{0,3}\s*Problem\b\s*:?.*$", ln, re.IGNORECASE):
            start_idx = i + 1
            break
    if start_idx is not None:
        buff: List[str] = []
        for ln in lines[start_idx:]:
            if re.match(r"^\s*#{1,6}\s+", ln):
                break
            # Stop at common next sections
            if re.match(r"^\s*(Acceptance Criteria|Constraints|Risks|Non-goals|Initial Tests)\b", ln, re.IGNORECASE):
                break
            buff.append(ln)
        text = "\n".join([ln for ln in buff]).strip()
        if text:
            # Trim to a reasonable size
            return text[:1000]
    # Fallback: first few lines of the doc or provided fallback
    if goal_md.strip():
        return "\n".join(goal_md.strip().splitlines()[:8])
    return fallback


def main() -> None:
    ap = argparse.ArgumentParser(description='Planner: generate IR from a goal')
    ap.add_argument('goal', nargs='?', help='Short description of the desired process (omit with --interactive)')
    ap.add_argument('--interactive', action='store_true', help='Run an interactive Q&A to collect a goal spec (uses local Ollama)')
    ap.add_argument('--model', default=os.environ.get('AUTOMATOR_PLANNER_MODEL', 'granite4:micro-h'), help='Ollama model to use for --interactive')
    ap.add_argument('--max-turns', type=int, default=8, help='Max Q&A turns for --interactive')
    ap.add_argument('--template', choices=['echo-write'], default='echo-write', help='Planner template to use')
    ap.add_argument('--out-ir', default=os.path.join(EXAMPLES_DIR, 'plan_echo.yaml'), help='Path to write planned IR (json/yaml)')
    ap.add_argument('--format', choices=['yaml', 'json'], default='yaml', help='Output format for IR file')
    ap.add_argument('--out-text', default=os.path.join(EXAMPLES_DIR, 'planner_output.txt'), help='Path to write output file used by the plan')
    args = ap.parse_args()

    if args.interactive:
        # Collect structured goal via local LLM interview flow
        print("[planner] Interactive mode using Ollama (model=", args.model, ")", sep='')
        transcript = run_interview_ollama(args.model, args.max_turns)
        goal_md = synthesize_goal_md_ollama(args.model, transcript)
        latest_path = write_goal_files(goal_md)
        print(f"[planner] Wrote goal doc: {latest_path}")
        # Derive compact problem summary to feed the template
        goal_text = extract_problem_summary(goal_md, fallback="User goal")
    else:
        if not args.goal:
            print("error: goal is required unless --interactive is used", flush=True)
            raise SystemExit(2)
        goal_text = args.goal

    if args.template == 'echo-write':
        ir = generate_echo_write_ir(goal_text, args.out_text)
    else:
        raise SystemExit(2)

    write_ir(ir, args.out_ir, args.format)
    print(args.out_ir)


if __name__ == '__main__':
    main()
