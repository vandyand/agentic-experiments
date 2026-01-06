"""Browser / Playwright helpers for agent personas and tool-style use.

This module intentionally keeps a small, schema-friendly surface area so it can be
wrapped as JSON tools for agents (via messages or capability specs).
"""

import asyncio
import base64
import json
from typing import Any, Dict, List, Literal

from playwright.async_api import Page, async_playwright


ARXIV_CS_AI_RECENT = "https://arxiv.org/list/cs.AI/recent"


# --- High-level JSON tool schemas -------------------------------------------------

# This mirrors the \"advisory council\" recommendation: a pragmatic 80/20 set of tools.
PLAYWRIGHT_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "navigate",
        "description": "Navigate to a URL and wait for page load",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Full URL to navigate to"},
                "wait_for": {
                    "type": "string",
                    "enum": ["load", "domcontentloaded", "networkidle"],
                    "description": "Wait strategy (default: load)",
                },
            },
            "required": ["url"],
        },
    },
    {
        "name": "get_page_content",
        "description": "Extract text content from the page",
        "input_schema": {
            "type": "object",
            "properties": {
                "selector": {
                    "type": "string",
                    "description": "Optional CSS selector to extract specific element. If empty, gets full page text.",
                },
                "max_length": {
                    "type": "integer",
                    "description": "Max characters to return (default 8000)",
                },
            },
        },
    },
    {
        "name": "click",
        "description": "Click an element on the page",
        "input_schema": {
            "type": "object",
            "properties": {
                "selector": {
                    "type": "string",
                    "description": "CSS selector or element identifier for what to click",
                },
                "button": {
                    "type": "string",
                    "enum": ["left", "right", "middle"],
                    "description": "Mouse button to use (default: left)",
                },
            },
            "required": ["selector"],
        },
    },
    {
        "name": "fill_input",
        "description": "Fill a text input field with text",
        "input_schema": {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS selector of the input field"},
                "text": {"type": "string", "description": "Text to enter"},
                "clear_first": {
                    "type": "boolean",
                    "description": "Clear field before typing (default: true)",
                },
            },
            "required": ["selector", "text"],
        },
    },
    {
        "name": "get_page_screenshot",
        "description": "Take a screenshot of the current page state",
        "input_schema": {
            "type": "object",
            "properties": {
                "selector": {
                    "type": "string",
                    "description": "Optional CSS selector to screenshot just that element",
                },
                "full_page": {
                    "type": "boolean",
                    "description": "Screenshot entire page (default: viewport only)",
                },
            },
        },
    },
    {
        "name": "press_key",
        "description": "Press a keyboard key (Enter, Escape, arrows, etc.)",
        "input_schema": {
            "type": "object",
            "properties": {
                "key": {
                    "type": "string",
                    "enum": [
                        "Enter",
                        "Escape",
                        "Tab",
                        "ArrowDown",
                        "ArrowUp",
                        "ArrowLeft",
                        "ArrowRight",
                        "Backspace",
                        "Delete",
                    ],
                    "description": "Key to press",
                }
            },
            "required": ["key"],
        },
    },
    {
        "name": "select_option",
        "description": "Select an option from a dropdown/select element",
        "input_schema": {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS selector of the select element"},
                "value": {
                    "type": "string",
                    "description": "Value or visible text of option to select",
                },
            },
            "required": ["selector", "value"],
        },
    },
    {
        "name": "wait_for_element",
        "description": "Wait for an element to appear on the page (up to timeout)",
        "input_schema": {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS selector to wait for"},
                "timeout_ms": {
                    "type": "integer",
                    "description": "Max milliseconds to wait (default: 30000)",
                },
            },
            "required": ["selector"],
        },
    },
]


# --- Low-level executor -----------------------------------------------------------


async def _run_playwright_tool(
    page: Page,
    tool_name: str,
    params: Dict[str, Any],
) -> Dict[str, Any]:
    """Execute a single tool against an existing Playwright page."""

    if tool_name == "navigate":
        url = str(params["url"])
        wait_for: Literal["load", "domcontentloaded", "networkidle"] = params.get("wait_for", "load")  # type: ignore[assignment]
        await page.goto(url, wait_until=wait_for)
        return {"status": "success", "current_url": page.url}

    if tool_name == "get_page_content":
        selector = params.get("selector")
        max_length = int(params.get("max_length", 8000))
        text: str
        if selector:
            el = await page.query_selector(selector)
            text = (await el.text_content()) if el is not None else ""
        else:
            text = (await page.text_content("body")) or ""
        return {"content": text[:max_length]}

    if tool_name == "click":
        selector = str(params["selector"])
        button = params.get("button", "left")
        await page.click(selector, button=button)
        return {"status": "success"}

    if tool_name == "fill_input":
        selector = str(params["selector"])
        text = str(params["text"])
        clear_first = bool(params.get("clear_first", True))
        if clear_first:
            await page.fill(selector, text)
        else:
            await page.type(selector, text)
        return {"status": "success"}

    if tool_name == "get_page_screenshot":
        selector = params.get("selector")
        full_page = bool(params.get("full_page", False))
        if selector:
            el = await page.query_selector(selector)
            if el is None:
                return {"status": "error", "error": f"selector {selector!r} not found"}
            data = await el.screenshot()
        else:
            data = await page.screenshot(full_page=full_page)
        b64 = base64.b64encode(data).decode("ascii")
        return {"status": "success", "screenshot_base64": b64, "format": "png"}

    if tool_name == "press_key":
        key = str(params["key"])
        await page.keyboard.press(key)
        return {"status": "success"}

    if tool_name == "select_option":
        selector = str(params["selector"])
        value = str(params["value"])
        await page.select_option(selector, value=value)
        return {"status": "success"}

    if tool_name == "wait_for_element":
        selector = str(params["selector"])
        timeout_ms = int(params.get("timeout_ms", 30_000))
        await page.wait_for_selector(selector, timeout=timeout_ms)
        return {"status": "success"}

    raise ValueError(f"Unknown Playwright tool: {tool_name!r}")


async def execute_playwright_steps(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Execute a sequence of Playwright tool steps in a single browser session.

    Each step is a dict of the form:
      {\"tool\": \"navigate\", \"input\": {...}}

    Returns a list of per-step results:
      [{\"tool\": \"navigate\", \"result\": {...}}, ...]
    """

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        results: List[Dict[str, Any]] = []

        try:
            for step in steps:
                tool_name = str(step.get("tool") or step.get("name"))
                params = dict(step.get("input") or step.get("params") or {})
                result = await _run_playwright_tool(page, tool_name, params)
                results.append({"tool": tool_name, "result": result})
        finally:
            await browser.close()

        return results


def execute_playwright_steps_sync(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Synchronous wrapper for ``execute_playwright_steps`` for use in personas."""

    return asyncio.run(execute_playwright_steps(steps))


# --- Higher-level helper retained from earlier experiment -------------------------


async def fetch_top_cs_ai_abstract() -> Dict[str, str]:
    """Fetch the top recent cs.AI paper from arXiv and return its abstract.

    Returns a dict with keys: ``title``, ``url``, and ``abstract``.
    """

    steps = [
        {"tool": "navigate", "input": {"url": ARXIV_CS_AI_RECENT, "wait_for": "networkidle"}},
        # The rest is handled by a couple of direct DOM queries on the abs page.
    ]

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        # Navigate to the listing page first.
        for step in steps:
            await _run_playwright_tool(page, step["tool"], step.get("input", {}))

        first_abs_link = await page.query_selector("dl > dt a[href^='/abs/']")
        if not first_abs_link:
            await browser.close()
            raise RuntimeError("Could not find first arXiv entry on cs.AI recent page")

        href = await first_abs_link.get_attribute("href")
        if not href:
            await browser.close()
            raise RuntimeError("First entry link missing href")

        abs_url = f"https://arxiv.org{href}"
        await page.goto(abs_url, wait_until="networkidle")

        abstract_block = await page.query_selector("blockquote.abstract")
        if not abstract_block:
            await browser.close()
            raise RuntimeError("Could not find abstract blockquote on abs page")

        abstract_text = (await abstract_block.inner_text()).strip()
        if abstract_text.lower().startswith("abstract"):
            parts = abstract_text.split(":", 1)
            if len(parts) == 2:
                abstract_text = parts[1].lstrip(" .")

        title_el = await page.query_selector("h1.title")
        raw_title = (await title_el.inner_text()).strip() if title_el else ""
        if raw_title.lower().startswith("title"):
            parts = raw_title.split(":", 1)
            if len(parts) == 2:
                raw_title = parts[1].strip()

        await browser.close()

        return {
            "title": raw_title,
            "url": abs_url,
            "abstract": abstract_text,
        }


def fetch_top_cs_ai_abstract_sync() -> Dict[str, str]:
    """Synchronous wrapper for ``fetch_top_cs_ai_abstract`` for use in personas."""

    return asyncio.run(fetch_top_cs_ai_abstract())


if __name__ == "__main__":  # simple manual smoke test
    result = fetch_top_cs_ai_abstract_sync()
    print(json.dumps(result, indent=2, ensure_ascii=False))
