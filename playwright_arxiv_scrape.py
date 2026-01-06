import asyncio
import json
from typing import Dict

from playwright.async_api import async_playwright


ARXIV_CS_AI_RECENT = "https://arxiv.org/list/cs.AI/recent"


async def fetch_top_cs_ai_abstract() -> Dict[str, str]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        # Go to the recent cs.AI list page
        await page.goto(ARXIV_CS_AI_RECENT, wait_until="networkidle")

        # The page is structured as <h3>New submissions</h3> followed by a <dl>
        # containing many <dt>/<dd> pairs. Each <dt> has an <a href="/abs/...">.
        # We grab the first such link.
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

        # On the abstract page, the abstract is inside a blockquote with class "abstract"
        abstract_block = await page.query_selector("blockquote.abstract")
        if not abstract_block:
            await browser.close()
            raise RuntimeError("Could not find abstract blockquote on abs page")

        abstract_text = (await abstract_block.inner_text()).strip()
        # Strip leading "Abstract: " if present
        if abstract_text.lower().startswith("abstract"):
            # e.g. "Abstract: text..." or "Abstract. text..."
            abstract_text = abstract_text.split(":", 1)[-1].lstrip(" .")

        # Title lives in h1.title with nested span descriptor
        title_el = await page.query_selector("h1.title")
        raw_title = (await title_el.inner_text()).strip() if title_el else ""
        # Typically like "Title: Some title" -> strip prefix
        if raw_title.lower().startswith("title"):
            raw_title = raw_title.split(":", 1)[-1].strip()

        await browser.close()

        return {
            "title": raw_title,
            "url": abs_url,
            "abstract": abstract_text,
        }


async def _main() -> None:
    result = await fetch_top_cs_ai_abstract()
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(_main())
