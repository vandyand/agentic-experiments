from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

from jsonschema import Draft7Validator

from schema_tools import hydrate_schema
from maptst_schedule import MaptstPlanSchedule, run_maptst
from web_tools import (
    brightdata_serp_search,
    brightdata_unblock_markdown,
    firecrawl_fetch_markdown,
)
from browser_tools import execute_playwright_steps_sync


ROOT = Path(__file__).resolve().parent
TRAJECTORY_SCHEMA_PATH = ROOT / "schemas" / "matt" / "trajectory.json"
SYSTEM_RESEARCH_SCHEMA_PATH = ROOT / "schemas" / "matt" / "system_research_plan.json"


# Lanes that MAPTST is known to handle well by default.
DEFAULT_MAPTST_LANES: List[str] = ["research", "design", "implementation", "evaluation", "testing"]


@dataclass
class MattTrajectory:
    """Typed wrapper around the MattTrajectory JSON object.

    This object encapsulates a *trajectory* for a project: how we intend to
    move from the original high-level goal to an executable MAPTST plan.
    """

    data: Dict[str, Any]

    @property
    def project_id(self) -> str:
        return str(self.data.get("project_id", ""))

    @property
    def original_goal(self) -> str:
        return str(self.data.get("original_goal", ""))

    @property
    def refined_goal(self) -> str:
        return str(self.data.get("refined_goal", ""))

    @property
    def maptst_goal(self) -> str:
        return str(self.data.get("maptst_goal", ""))

    @property
    def lanes(self) -> List[str]:
        return list(self.data.get("lanes") or [])

    @property
    def horizon(self) -> str:
        return str(self.data.get("horizon", ""))

    @property
    def risk_profile(self) -> str:
        return str(self.data.get("risk_profile", ""))

    @property
    def phases(self) -> List[Dict[str, Any]]:
        return list(self.data.get("phases") or [])

    @property
    def guidance_for_maptst(self) -> str:
        return str(self.data.get("guidance_for_maptst", ""))

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.data)


_TRAJ_SCHEMA: Dict[str, Any] | None = None
_TRAJ_VALIDATOR: Draft7Validator | None = None

_SYS_RESEARCH_SCHEMA: Dict[str, Any] | None = None
_SYS_RESEARCH_VALIDATOR: Draft7Validator | None = None


def _load_trajectory_schema() -> Dict[str, Any]:
    with TRAJECTORY_SCHEMA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def _get_trajectory_validator() -> Draft7Validator:
    global _TRAJ_SCHEMA, _TRAJ_VALIDATOR
    if _TRAJ_VALIDATOR is None:
        _TRAJ_SCHEMA = _load_trajectory_schema()
        _TRAJ_VALIDATOR = Draft7Validator(_TRAJ_SCHEMA)
    return _TRAJ_VALIDATOR


def validate_trajectory(data: Dict[str, Any]) -> None:
    _get_trajectory_validator().validate(data)


def _get_system_research_validator() -> Draft7Validator:
    global _SYS_RESEARCH_SCHEMA, _SYS_RESEARCH_VALIDATOR
    if _SYS_RESEARCH_VALIDATOR is None:
        with SYSTEM_RESEARCH_SCHEMA_PATH.open("r", encoding="utf-8") as f:
            _SYS_RESEARCH_SCHEMA = json.load(f)
        _SYS_RESEARCH_VALIDATOR = Draft7Validator(_SYS_RESEARCH_SCHEMA)
    return _SYS_RESEARCH_VALIDATOR


def _plan_system_research(overall_goal: str) -> Dict[str, Any]:
    """Ask an internal SystemResearcher to design an exploration plan.

    This uses the MattSystemResearchPlan schema and is intentionally
    *read-only*: the resulting plan is later executed by the host
    process using safe file listing and file reads only.
    """

    system_prompt = (
        "You are MATT.SystemResearcher, a sub-agent responsible for researching "
        "the current codebase and system state using a *read-only file explorer* "
        "tool. You can list files and read their contents, but you CANNOT modify "
        "any files.\n\n"
        "Your job is to design a small, focused research plan so that another "
        "process can execute it against the local filesystem."
    )

    user_prompt = (
        "Overall goal:\n"
        f"{overall_goal}\n\n"
        "Design a MattSystemResearchPlan JSON object that:\n"
        "- Summarizes your focus in focus_summary.\n"
        "- Specifies a handful of file_queries (2–6) that will help you "
        "understand the existing agents, planning/evaluation loops, and any "
        "relevant experiments.\n"
        "- Uses glob_patterns rooted at the repo root (e.g., 'schemas/maptst/*.json', "
        "'macgt_*.py', 'scripts/*.py').\n"
        "- Uses conservative max_files and max_snippet_chars so the execution "
        "environment can stay fast and lightweight.\n"
        "Return STRICT JSON only."
    )

    message = f"{system_prompt}\n\n{user_prompt}"
    raw_plan = hydrate_schema(SYSTEM_RESEARCH_SCHEMA_PATH, message)
    _get_system_research_validator().validate(raw_plan)
    return raw_plan


def _execute_system_research_plan(
    plan: Dict[str, Any],
    max_total_chars: int = 6000,
) -> str:
    """Execute a MattSystemResearchPlan using a read-only file explorer.

    This function performs the actual file exploration:
      - Expands glob patterns relative to the repo root.
      - Filters out obvious large / irrelevant directories (.git, .venv, etc.).
      - Reads small snippets from a bounded number of files.
    It returns a textual summary suitable for feeding into the SystemResearcher.
    """

    focus_summary = str(plan.get("focus_summary", "")).strip()
    file_queries = list(plan.get("file_queries") or [])

    lines: List[str] = []
    if focus_summary:
        lines.append("SystemResearcher focus_summary:")
        lines.append(focus_summary)
        lines.append("")

    seen_paths: set[str] = set()

    for idx, fq in enumerate(file_queries):
        desc = str(fq.get("description", "")).strip()
        glob_patterns = fq.get("glob_patterns") or []
        max_files = int(fq.get("max_files") or 10)
        max_files = max(1, min(max_files, 50))
        max_snippet_chars = int(fq.get("max_snippet_chars") or 1200)
        max_snippet_chars = max(200, min(max_snippet_chars, 8000))

        lines.append(f"[Query {idx + 1}] {desc}")

        patterns: List[str] = glob_patterns if isinstance(glob_patterns, list) else []
        if not patterns:
            # Default to a couple of safe patterns if none were specified.
            patterns = ["*.py", "schemas/**/*.json", "scripts/*.py"]

        matched_files: List[Path] = []
        for pattern in patterns:
            # Ensure we stay within ROOT and avoid large / irrelevant dirs.
            for path in ROOT.rglob(pattern):
                rel = path.relative_to(ROOT)
                rel_str = str(rel)
                if any(
                    part.startswith(".")
                    or part in {"__pycache__", "local-interpreter", "kagl", "runs", ".venv"}
                    for part in rel.parts
                ):
                    continue
                if rel_str in seen_paths:
                    continue
                seen_paths.add(rel_str)
                matched_files.append(path)
                if len(matched_files) >= max_files:
                    break
            if len(matched_files) >= max_files:
                break

        if not matched_files:
            lines.append("  (no files matched these patterns)")
            lines.append("")
            continue

        for path in matched_files:
            rel = path.relative_to(ROOT)
            lines.append(f"  --- {rel} ---")
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                lines.append(f"  [error reading file: {exc}]")
                continue
            snippet = text[:max_snippet_chars]
            lines.append(snippet)
            lines.append("")

        if sum(len(l) for l in lines) > max_total_chars:
            lines.append("[system_research truncated due to max_total_chars]")
            break

    joined = "\n".join(lines)
    if len(joined) > max_total_chars:
        joined = joined[:max_total_chars] + "\n\n[system_state_context truncated]"
    return joined


def _gather_system_state_context(overall_goal: str, max_chars: int = 6000) -> str:
    """Run an agentic, read-only SystemResearcher over the local codebase.

    This first asks the model (via MattSystemResearchPlan) to design an
    exploration plan, then executes that plan using a read-only file
    explorer (glob + small file snippets). If anything fails, it falls
    back to a minimal handcrafted summary.
    """

    try:
        plan = _plan_system_research(overall_goal)
        context = _execute_system_research_plan(plan, max_total_chars=max_chars)
        return context
    except Exception as exc:
        # Fail soft: provide at least a very small static snapshot.
        parts: List[str] = []
        parts.append(
            "SystemResearcher fallback context due to error while planning or "
            f"executing system research: {exc}"
        )
        parts.append(
            "Core components in this repo include MAPTST (planning), MACGT "
            "(code generation), and MAAT (assessment), plus web research tools "
            "for Bright Data and Playwright."
        )
        todo_path = ROOT / "todo.md"
        if todo_path.is_file():
            try:
                todo_text = todo_path.read_text(encoding="utf-8")
                parts.append("Excerpt from todo.md:\n" + todo_text[: max_chars // 2])
            except Exception:
                pass
        text = "\n\n".join(parts)
        if len(text) > max_chars:
            text = text[:max_chars] + "\n\n[system_state_context truncated]"
        return text


def _gather_web_research_for_goal(
    goal: str,
    max_results: int = 5,
    max_content_chars: int = 4000,
) -> Dict[str, Any]:
    """Use Bright Data (and optionally Playwright) to research the goal.

    This function implements the concrete behaviour of the WebResearcher
    sub-agent for MATT. It is intentionally conservative and fails soft:
    if Bright Data or Playwright are misconfigured, it returns a small
    dict explaining the failure instead of raising.
    """

    info: Dict[str, Any] = {
        "query": goal,
        "backend": "brightdata+playwright",
        "search_results": [],
    }

    try:
        # 1) Search via Bright Data SERP API (with on-disk cache).
        results = brightdata_serp_search(query=goal, max_results=max_results)
        info["search_results"] = results

        if not results:
            info["note"] = (
                "Bright Data SERP returned no results. This may indicate missing "
                "BRIGHTDATA_API_KEY/BRIGHTDATA_SERP_ZONE or genuine zero hits."
            )
            return info

        # 2) Fetch the top result's page content using a tiered strategy.
        top = results[0]
        url = str(top.get("url") or "").strip()
        if not url:
            return info

        info["top_url"] = url
        content = ""

        # 2a) Try Firecrawl markdown (if configured).
        content = firecrawl_fetch_markdown(url) or ""

        # 2b) If Firecrawl is unavailable or empty, fall back to Playwright.
        if not content:
            steps = [
                {
                    "tool": "navigate",
                    "input": {"url": url, "wait_for": "load"},
                },
                {
                    "tool": "get_page_content",
                    "input": {"selector": "body", "max_length": max_content_chars},
                },
            ]
            try:
                step_results = execute_playwright_steps_sync(steps)
                if len(step_results) >= 2:
                    content = (
                        step_results[1].get("result", {}).get("content", "") or ""
                    )
            except Exception as exc:
                info["playwright_error"] = str(exc)

        # 2c) If both free options fail, optionally fall back to Bright Data Web Unlocker.
        if not content and os.environ.get("BRIGHTDATA_UNLOCKER_ZONE"):
            md = brightdata_unblock_markdown(url)
            if md:
                content = md

        if content:
            info["top_page"] = {
                "url": url,
                "content_snippet": content[:max_content_chars],
            }

    except Exception as exc:
        info["error"] = f"web_research_failed: {exc}"

    return info


def _normalize_maptst_lanes(raw_lanes: List[str] | None) -> List[str]:
    """Normalize trajectory lanes into MAPTST-friendly workstreams.

    This prevents leaking MATT *role names* (Strategist, SystemResearcher, etc.)
    into MAPTST, which expects generic execution lanes like 'research' or
    'implementation'.
    """

    if not raw_lanes:
        return list(DEFAULT_MAPTST_LANES)

    # Names that belong to internal MATT roles, not execution lanes.
    _matt_role_names = {
        "strategist",
        "systemresearcher",
        "webresearcher",
        "riskofficer",
        "trajectorysequencer",
        "visionary",
    }

    normalized: List[str] = []
    for lane in raw_lanes:
        s = str(lane).strip()
        if not s:
            continue
        key = s.replace(" ", "").lower()
        if key in _matt_role_names:
            # Skip explicit MATT roles; they are modeled inside the prompt,
            # not as MAPTST execution workstreams.
            continue
        normalized.append(s)

    # If nothing usable remains, fall back to a known-good default set.
    if not normalized:
        return list(DEFAULT_MAPTST_LANES)

    # De-duplicate while preserving order.
    seen: set[str] = set()
    deduped: List[str] = []
    for lane in normalized:
        if lane.lower() in seen:
            continue
        seen.add(lane.lower())
        deduped.append(lane)

    return deduped


def run_matt(
    overall_goal: str,
    project_id: str | None = None,
) -> MattTrajectory:
    """Run MATT (multi-agent trajectory team) for an overall goal.

    Conceptually, MATT is a *meta-planning* team that sits upstream of
    MAPTST. Internally, it coordinates several roles:

      - Strategist: clarifies the original goal, surfaces constraints,
        and picks a planning horizon.
      - SystemResearcher: uses a read-only file explorer tool to study
        the current system state and existing agents/architectures,
        ensuring the trajectory is realistic and aligned with what
        already exists.
      - WebResearcher: uses Bright Data SERP search and, when helpful,
        Playwright / Web Unlocker to pull in external context relevant
        to the goal.
      - RiskOfficer: sets the risk_profile and identifies major
        tradeoffs between speed, reliability, and scope.
      - TrajectorySequencer: proposes high-level phases and suggests
        execution lanes (e.g., research, design, implementation,
        evaluation/test) that MAPTST will use to organize tasks.
      - Visionary: articulates a longer-term direction and ensures the
        trajectory and phases are consistent with that north star, but "
        "keeps proposals grounded in what this repository can actually "
        "implement over the next few months.

    The final output is a single strict-JSON object conforming to
    trajectory.json. It must:
      - Preserve the original high-level goal.
      - Provide a refined_goal that is more operational.
      - Provide a maptst_goal that is safe to pass directly to MAPTST.
      - Propose a concrete set of lanes tailored to the goal, using "
        "generic workstreams like research/design/implementation/"
        "evaluation/testing/deployment.\n"
      - Define a coherent set of phases that trace a plausible "
        "trajectory through those lanes and support a longer-term "
        "vision, while remaining implementable within this repository."
    """

    system_state_context = _gather_system_state_context(overall_goal)
    web_context = _gather_web_research_for_goal(overall_goal, max_results=3)

    system_prompt = (
        "You are MATT, a multi-agent trajectory team responsible for setting "
        "the trajectory for MAPTST (a multi-agent plan task schedule team) "
        "specifically for this repository of Python-based agent systems.\n"
        "Internally, you coordinate six roles:\n"
        "- Strategist: clarifies the high-level goal, scope, and horizon.\n"
        "- SystemResearcher: reads the provided system_state_context to "
        "understand existing agents, tools, and constraints.\n"
        "- WebResearcher: uses the provided web_research_context (fetched via "
        "Bright Data SERP and optionally Playwright / Web Unlocker) to anchor "
        "the trajectory in current external realities.\n"
        "- RiskOfficer: chooses an appropriate risk_profile "
        "('conservative', 'balanced', or 'aggressive') and calls out major "
        "tradeoffs.\n"
        "- TrajectorySequencer: proposes phases and MAPTST lanes that define "
        "how work should flow from idea to outcome. Lanes must be generic "
        "execution workstreams such as 'research', 'design', 'implementation', "
        "'evaluation', or 'testing' (do NOT use internal role names like "
        "'Strategist' or 'SystemResearcher' as lane names).\n"
        "- Visionary: focuses on longer-term evolution of the system and "
        "ensures that refined_goal, phases, and guidance_for_maptst make "
        "sense over a multi-cycle horizon, but MUST stay grounded in "
        "capabilities that can be implemented by extending this codebase.\n\n"
        "You must output exactly ONE JSON object conforming to the "
        "MattTrajectory schema (no prose, no markdown). Use the lanes you "
        "propose as the lanes MAPTST will use when generating a plan. Lanes "
        "should reflect generic workstreams, not the names of your internal "
        "MATT roles.\n"
    )

    user_prompt_parts: List[str] = []
    user_prompt_parts.append("Overall goal:")
    user_prompt_parts.append(overall_goal)

    if project_id:
        user_prompt_parts.append("")
        user_prompt_parts.append(f"Project id (if known): {project_id}")

    user_prompt_parts.append("")
    user_prompt_parts.append("System state context for SystemResearcher:")
    user_prompt_parts.append(system_state_context)

    user_prompt_parts.append("")
    user_prompt_parts.append("Web research context for WebResearcher (JSON):")
    user_prompt_parts.append(json.dumps(web_context, indent=2))

    user_prompt_parts.append("")
    user_prompt_parts.append(
        "Design a realistic trajectory with multiple phases and clear "
        "guidance_for_maptst so that a downstream MAPTST invocation can "
        "produce a detailed plan-and-schedule aligned with this trajectory."
    )

    user_prompt = "\n".join(user_prompt_parts)
    message = f"{system_prompt}\n{user_prompt}"

    raw = hydrate_schema(TRAJECTORY_SCHEMA_PATH, message)
    validate_trajectory(raw)
    return MattTrajectory(raw)


def run_matt_plus_maptst(
    overall_goal: str,
    project_id: str | None = None,
    lanes_override: List[str] | None = None,
) -> Tuple[MattTrajectory, MaptstPlanSchedule]:
    """End-to-end helper: run MATT, then MAPTST using its output.

    - First, call MATT to set the trajectory and propose lanes.
    - Then, call MAPTST with the chosen maptst_goal and lanes.
    """

    trajectory = run_matt(overall_goal=overall_goal, project_id=project_id)

    # Normalize lanes so MAPTST sees generic workstreams, not MATT role names.
    if lanes_override is not None:
        lanes = _normalize_maptst_lanes(lanes_override)
    else:
        lanes = _normalize_maptst_lanes(trajectory.lanes)
    goal_for_maptst = (
        trajectory.maptst_goal
        or trajectory.refined_goal
        or trajectory.original_goal
        or overall_goal
    )

    plan = run_maptst(goal=goal_for_maptst, lanes=lanes)
    return trajectory, plan


if __name__ == "__main__":
    example_goal = (
        "Stand up a production-ready multi-agent planning and code-generation "
        "pipeline that can take business goals to evaluated code artifacts."
    )
    traj, plan = run_matt_plus_maptst(example_goal, project_id="example-matt-maptst")
    print("=== MattTrajectory ===")
    print(json.dumps(traj.to_dict(), indent=2))
    print("\n=== MaptstPlanSchedule ===")
    print(json.dumps(plan.to_dict(), indent=2))

