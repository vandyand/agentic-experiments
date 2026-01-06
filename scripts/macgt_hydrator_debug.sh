#!/usr/bin/env bash
set -euo pipefail

# Simple debug helper to inspect what the OpenAI hydrator returns
# for the MacgtCodingChallenge schema in your local environment.
#
# Usage (from repo root):
#   bash scripts/macgt_hydrator_debug.sh
#
# It will:
#   - Write a long, multiline prompt to runs/macgt_debug_message.txt
#   - Call openai_json_schemas/openai_json_of_schema.sh with --verbose
#   - Print the full Responses API JSON to stdout so we can see
#     whether there is an error object, an unexpected shape, etc.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MSG_FILE="$ROOT/runs/macgt_debug_message.txt"
SCHEMA_FILE="$ROOT/schemas/macgt/coding_challenge.json"
HYDRATOR="$ROOT/openai_json_schemas/openai_json_of_schema.sh"

mkdir -p "$ROOT/runs"

cat > "$MSG_FILE" <<'EOF'
You are a coding-challenge designer for an autonomous multi-agent code generation lab.
Given the instruction below, instantiate a single JSON object that follows the `MacgtCodingChallenge` schema. The challenge must:
- Target the specified programming language.
- Use `target_function` as the name of the function students must implement (typically 'solve').
- Provide a concise but precise problem description.
- Include starter_code with a function skeleton using the target_function name.
- Provide at least 3 test cases, including edge cases where appropriate.
- Keep the problem solvable within a few minutes of focused work for the given difficulty level.

Avoid referencing any external services or files; challenges should be pure Python and self-contained.

Difficulty: medium
Language: python
Tags: data-structures, monotonic-stack, algorithm

High-level instruction:
Count visible pairs of towers. Given a list heights of non-negative integers representing heights of towers in a line, count how many pairs (i, j) with i < j can see each other. Towers i and j can see each other if every tower k with i < k < j has height[k] <= min(heights[i], heights[j]); in other words, no tower between them is taller than the shorter of the two. Implement visible_pairs(heights: List[int]) -> int. The function should run in O(n) time and O(n) memory, handle duplicates correctly, and work for empty input. Use a single function and keep the solution under ~50 lines of Python.
EOF

echo "[macgt_hydrator_debug] Repo root: $ROOT"
echo "[macgt_hydrator_debug] Schema:    $SCHEMA_FILE"
echo "[macgt_hydrator_debug] Message:   $MSG_FILE"
echo
echo "[macgt_hydrator_debug] Calling hydrator with --verbose and model=gpt-5-nano..."
echo

bash "$HYDRATOR" \
  --schema "$SCHEMA_FILE" \
  --message-file "$MSG_FILE" \
  --model gpt-5-nano \
  --timeout 120 \
  --verbose

