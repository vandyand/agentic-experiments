import os
import sys
from typing import Optional

from web_tools import brightdata_unblock_markdown


def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if not os.environ.get("BRIGHTDATA_API_KEY"):
        print("ERROR: BRIGHTDATA_API_KEY is not set in the environment.")
        return 1
    if not os.environ.get("BRIGHTDATA_UNLOCKER_ZONE"):
        print("ERROR: BRIGHTDATA_UNLOCKER_ZONE is not set in the environment.")
        return 1

    if not argv:
        print("Usage: python -m scripts.demo_brightdata_unblock <URL>")
        print("Example: python -m scripts.demo_brightdata_unblock https://example.com")
        return 1

    url = argv[0]
    print(f"[demo_brightdata_unblock] Fetching via Web Unlocker: {url!r}")

    md = brightdata_unblock_markdown(url)
    if md is None:
        print("[demo_brightdata_unblock] Failed to fetch markdown content.")
        return 1

    print(f"[demo_brightdata_unblock] Success. Markdown length: {len(md)} chars")
    print("\n--- Snippet ---")
    print(md[:800])
    print("---------------")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

