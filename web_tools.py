import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from rdflib.plugins.sparql import prepareQuery

try:  # Optional Firecrawl SDK (v2)
    from firecrawl import Firecrawl  # type: ignore[import]
except Exception:  # pragma: no cover - defensive
    Firecrawl = None  # type: ignore[assignment]


ROOT = Path(__file__).resolve().parent
RUNS_DIR = ROOT / "runs"
BRIGHTDATA_CACHE_PATH = RUNS_DIR / "brightdata_serp_cache.jsonl"


def fetch_searxng_snippets(
    base_url: Optional[str],
    query: str,
    max_results: int = 5,
    timeout: int = 8,
) -> List[Dict[str, Any]]:
    """Fetch a few search results from SearxNG (if configured).

    Returns a list of dicts with `title`, `url`, and optional `content`.
    """

    if not base_url:
        return []

    # Append query parameter safely.
    if "?" in base_url:
        url = f"{base_url}&q={urllib.parse.quote_plus(query)}&format=json"
    else:
        url = f"{base_url}?q={urllib.parse.quote_plus(query)}&format=json"

    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            try:
                data = json.loads(body)
            except json.JSONDecodeError as exc:
                # Surface JSON decoding issues so callers can distinguish "no
                # results" from "backend misconfigured / returning HTML".
                print(f"[searxng_search] ERROR decoding JSON from {url!r}: {exc}")
                return []
    except Exception as exc:
        # Swallowing all exceptions here made genuine connectivity / config
        # problems indistinguishable from "legitimate zero results". Log a
        # concise error so higher-level loops (e.g. market_research_loop) can
        # see that the backend is unhealthy.
        print(f"[searxng_search] ERROR fetching {url!r}: {exc}")
        return []

    results: List[Dict[str, Any]] = []
    for item in data.get("results", [])[:max_results]:
        results.append(
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "content": item.get("content", ""),
            }
        )
    return results


def searxng_search(
    query: str,
    max_results: int = 5,
    timeout: int = 8,
) -> List[Dict[str, Any]]:
    """High-level helper that reads SEARXNG_URL from the environment.

    If SEARXNG_URL is unset or blank, returns an empty list.
    """

    base_url = os.environ.get("SEARXNG_URL") or os.environ.get("SEARXNG_BASE_URL")
    # Provide a pragmatic default for local Docker setups if no env var is set.
    if not base_url:
        base_url = "http://localhost:8080/search"
    return fetch_searxng_snippets(base_url=base_url, query=query, max_results=max_results, timeout=timeout)


def _load_brightdata_cache(
    query: str,
    max_results: int,
    hl: str,
    gl: str,
) -> Optional[List[Dict[str, Any]]]:
    """Return cached Bright Data SERP results if fresh, else None."""

    if not BRIGHTDATA_CACHE_PATH.is_file():
        return None

    ttl_seconds = int(os.environ.get("BRIGHTDATA_CACHE_TTL_SECONDS", "86400"))
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=ttl_seconds)

    latest_match: Optional[Dict[str, Any]] = None

    try:
        with BRIGHTDATA_CACHE_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("query") != query:
                    continue
                if rec.get("hl") != hl or rec.get("gl") != gl:
                    continue
                ts_str = rec.get("ts")
                if not ts_str:
                    continue
                try:
                    ts = datetime.fromisoformat(ts_str)
                except Exception:
                    continue
                if ts < cutoff:
                    continue
                latest_match = rec
    except Exception as exc:
        print(f"[brightdata_serp] WARNING: failed to read cache: {exc}")
        return None

    if not latest_match:
        return None

    results = latest_match.get("results") or []
    if not isinstance(results, list):
        return None
    return results[:max_results]


def _append_brightdata_cache(
    query: str,
    results: List[Dict[str, Any]],
    hl: str,
    gl: str,
) -> None:
    """Append a cache record for a Bright Data SERP response."""

    try:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "query": query,
            "hl": hl,
            "gl": gl,
            "results": results,
        }
        with BRIGHTDATA_CACHE_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception as exc:
        print(f"[brightdata_serp] WARNING: failed to write cache: {exc}")


def brightdata_serp_search(
    query: str,
    max_results: int = 5,
    hl: str = "en",
    gl: str = "us",
    timeout: int = 20,
    engine: str = "google",
) -> List[Dict[str, Any]]:
    """Search Google via Bright Data SERP API.

    This uses the synchronous `/request` endpoint with `data_format="parsed_light"`
    so we get a compact JSON structure. It expects:

      - BRIGHTDATA_API_KEY   (Bearer token)
      - BRIGHTDATA_SERP_ZONE (SERP API zone name)

    The `engine` parameter controls which search engine is queried by adjusting
    the underlying search URL (e.g., Google, Bing, DuckDuckGo). The default is
    Google for backward compatibility.

    Returns a list of dicts with `title`, `url`, and `content`.
    """

    api_key = os.environ.get("BRIGHTDATA_API_KEY")
    zone = os.environ.get("BRIGHTDATA_SERP_ZONE")
    if not api_key or not zone:
        # Fail soft so callers can fall back to other backends.
        missing = "BRIGHTDATA_API_KEY" if not api_key else "BRIGHTDATA_SERP_ZONE"
        print(f"[brightdata_serp] missing {missing}; returning no results")
        return []

    # Build a search URL for the chosen engine; Bright Data parses SERP from this.
    engine = (engine or "google").lower()
    engine_domains = {
        "google": "https://www.google.com/search",
        "bing": "https://www.bing.com/search",
        "duckduckgo": "https://duckduckgo.com/",
        "yahoo": "https://search.yahoo.com/search",
    }
    base_url = engine_domains.get(engine, engine_domains["google"])
    encoded_q = urllib.parse.quote_plus(query)
    # Most engines accept `q`; `hl`/`gl` are primarily Google-centric but harmless.
    if "duckduckgo.com" in base_url:
        search_url = f"{base_url}?q={encoded_q}"
    else:
        search_url = f"{base_url}?q={encoded_q}&hl={hl}&gl={gl}"

    # Check cache first.
    cached = _load_brightdata_cache(query=query, max_results=max_results, hl=hl, gl=gl)
    if cached is not None:
        return cached

    payload: Dict[str, Any] = {
        "zone": zone,
        "url": search_url,
        "format": "raw",
        "data_format": "parsed_light",
    }

    req = urllib.request.Request(
        "https://api.brightdata.com/request",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            try:
                data = json.loads(body)
            except json.JSONDecodeError as exc:
                print(f"[brightdata_serp] ERROR decoding JSON response: {exc}")
                return []
    except Exception as exc:
        print(f"[brightdata_serp] ERROR fetching SERP data: {exc}")
        return []

    # Parsed-light responses expose organic results under 'organic'.
    organic = data.get("organic") or []
    results: List[Dict[str, Any]] = []
    for item in organic[:max_results]:
        results.append(
            {
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "content": item.get("description", ""),
            }
        )

    # Cache successful result set for future reuse.
    if results:
        _append_brightdata_cache(query=query, results=results, hl=hl, gl=gl)

    return results


def brightdata_unblock_markdown(
    url: str,
    *,
    timeout: int = 60,
) -> Optional[str]:
    """Fetch a page as markdown via Bright Data Web Unlocker API.

    This uses the generic `/request` endpoint with `data_format="markdown"`,
    expecting:

      - BRIGHTDATA_API_KEY          (Bearer token)
      - BRIGHTDATA_UNLOCKER_ZONE    (Web Unlocker API zone name)

    Returns the markdown response body on success, or None on failure.
    """

    api_key = os.environ.get("BRIGHTDATA_API_KEY")
    zone = os.environ.get("BRIGHTDATA_UNLOCKER_ZONE")
    if not api_key or not zone:
        missing = "BRIGHTDATA_API_KEY" if not api_key else "BRIGHTDATA_UNLOCKER_ZONE"
        print(f"[brightdata_unblock] missing {missing}; cannot fetch markdown")
        return None

    payload: Dict[str, Any] = {
        "zone": zone,
        "url": url,
        "format": "raw",
        "data_format": "markdown",
    }

    req = urllib.request.Request(
        "https://api.brightdata.com/request",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            # Web Unlocker markdown responses are returned as plain text.
            body = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        print(f"[brightdata_unblock] ERROR fetching markdown for {url!r}: {exc}")
        return None

    if not body.strip():
        return None
    return body


def wikidata_sparql(
    query: str,
    endpoint: Optional[str] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Execute a SPARQL query against the local Wikidata endpoint.

    This assumes the qEndpoint Docker container is running and reachable.

    - If `endpoint` is None, it uses WIKIDATA_SPARQL_URL or defaults to
      http://localhost:1234/api/endpoint/sparql
    - Always asks for JSON SPARQL results.
    """

    # Step 1: fast, local syntax validation (no network).
    try:
        prepareQuery(query)
    except Exception as exc:  # pragma: no cover - defensive
        raise ValueError(f"SPARQL syntax error: {exc}") from exc

    endpoint_url = endpoint or os.environ.get("WIKIDATA_SPARQL_URL")
    if not endpoint_url:
        endpoint_url = "http://localhost:1234/api/endpoint/sparql"

    params = urllib.parse.urlencode({"query": query, "format": "json"})
    url = f"{endpoint_url}?{params}"

    with urllib.request.urlopen(url, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data


def firecrawl_fetch_markdown(
    url: str,
    *,
    only_main_content: bool = True,  # retained for future use if needed
    timeout: int = 60,
) -> Optional[str]:
    """Fetch a page as markdown via Firecrawl (v2 SDK).

    Requires FIRECRAWL_API_KEY in the environment and the `firecrawl` package.
    Returns markdown string on success, or None on failure.
    """

    api_key = os.environ.get("FIRECRAWL_API_KEY")
    if not api_key:
        print("[firecrawl] missing FIRECRAWL_API_KEY; cannot fetch markdown")
        return None

    if Firecrawl is None:
        print("[firecrawl] Firecrawl SDK not installed; cannot fetch markdown")
        return None

    try:
        client = Firecrawl(api_key=api_key)
        # Match scripts/fetch_brightdata_docs.py: use scrape(url, formats=["markdown"])
        result = client.scrape(url=url, formats=["markdown"])
    except Exception as exc:
        print(f"[firecrawl] ERROR fetching markdown for {url!r}: {exc}")
        return None

    # Firecrawl v2 may return a Document-like object or a dict.
    md: Optional[str]
    if hasattr(result, "markdown"):
        md = getattr(result, "markdown", None)
    elif isinstance(result, dict):
        md = result.get("markdown")  # type: ignore[assignment]
    else:
        print("[firecrawl] Unexpected response type from Firecrawl.scrape")
        return None

    if not isinstance(md, str) or not md.strip():
        return None
    return md

