import json
import subprocess
from pathlib import Path
from typing import Any, Dict


REPO_ROOT = Path(__file__).resolve().parent
# Use the top-level openai_json_schemas helpers for all schema generation
# and hydration. The older x41_bkup copy has been removed.
OPENAI_SCHEMA_DIR = REPO_ROOT / "openai_json_schemas"


class SchemaToolError(RuntimeError):
    """Raised when an OpenAI schema helper script fails."""


def _run_shell(cmd: list[str]) -> str:
    """Run a shell command in the repo root and return stdout, raising on failure."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        raise SchemaToolError(
            f"Command failed: {' '.join(cmd)}\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}"
        ) from exc
    return proc.stdout


def gen_vetted_schema(message: str, output_path: Path) -> Path:
    """
    Generate a JSON Schema from a natural-language description, then vet it.

    This is a thin Python wrapper around:
    - openai_gen_json_schema.sh
    - openai_schema_vetter.sh
    """
    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    raw_path = output_path.with_suffix(".raw.json")

    gen_script = OPENAI_SCHEMA_DIR / "openai_gen_json_schema.sh"
    vet_script = OPENAI_SCHEMA_DIR / "openai_schema_vetter.sh"

    _run_shell(
        [
            "bash",
            str(gen_script),
            "--message",
            message,
            "--outputfile",
            str(raw_path),
        ]
    )

    _run_shell(
        [
            "bash",
            str(vet_script),
            "--schema",
            str(raw_path),
            "--outputfile",
            str(output_path),
        ]
    )

    return output_path


def hydrate_schema(schema_path: Path, message: str) -> Dict[str, Any]:
    """
    Hydrate a JSON instance that conforms to the given schema.

    Uses openai_json_of_schema.sh and returns the parsed JSON output.
    """
    schema_path = schema_path.resolve()
    if not schema_path.is_file():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")

    hydrator = OPENAI_SCHEMA_DIR / "openai_json_of_schema.sh"

    base_cmd: list[str] = [
        "bash",
        str(hydrator),
        "--schema",
        str(schema_path),
        "--message",
        message,
        "--model",
        "gpt-5-nano",
        "--timeout",
        "120",
    ]

    # First attempt: rely on the helper's default behavior of printing only the
    # hydrated JSON instance. This keeps us aligned with the rest of the repo.
    stdout = _run_shell(base_cmd)
    text = stdout.strip()
    if text:
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise SchemaToolError(
                f"Hydrator output is not valid JSON:\n{text}"
            ) from exc

    # Fallback: run in verbose mode, parse the full Responses API JSON ourselves,
    # and extract the hydrated object from the first message-type output.
    verbose_cmd = base_cmd + ["--verbose"]
    verbose_out = _run_shell(verbose_cmd).strip()
    if not verbose_out:
        raise SchemaToolError("Hydrator returned empty output (even in verbose mode).")

    try:
        resp = json.loads(verbose_out)
    except json.JSONDecodeError as exc:
        raise SchemaToolError(
            f"Hydrator verbose output is not valid JSON:\n{verbose_out[:4000]}"
        ) from exc

    hydrated_str = ""
    for item in resp.get("output", []):
        if item.get("type") != "message":
            continue
        content = item.get("content") or []
        if not content:
            continue
        first = content[0]
        text_field = first.get("text") or ""
        if isinstance(text_field, str) and text_field.strip():
            hydrated_str = text_field.strip()
            break

    if not hydrated_str:
        raise SchemaToolError(
            "Hydrator verbose output did not contain a message.text field with hydrated JSON."
        )

    try:
        return json.loads(hydrated_str)
    except json.JSONDecodeError as exc:
        raise SchemaToolError(
            f"Hydrated payload from verbose output is not valid JSON:\n{hydrated_str[:4000]}"
        ) from exc


if __name__ == "__main__":
    # Simple smoke test when run directly: hydrate a CapabilitySpec if present.
    cap_schema = REPO_ROOT / "schemas" / "capability_spec_schema.json"
    if cap_schema.is_file():
        example_message = (
            "Instantiate a minimal CapabilitySpec for a no-op test capability "
            "with id 'noop-test', a short name and description, empty tags, "
            "and trivial input/output/effect schemas. Use implementation.kind 'python_function'."
        )
        try:
            instance = hydrate_schema(cap_schema, example_message)
            print(json.dumps(instance, indent=2, sort_keys=True))
        except Exception as exc:  # pragma: no cover - manual smoke path
            raise SystemExit(f"Schema hydrator smoke test failed: {exc}")
    else:
        print("No capability_spec_schema.json found; nothing to do.")

