#!/usr/bin/env python3
"""
Fetch Bright Data documentation and convert to LLM-ready markdown.
Uses Firecrawl's free tier (500 credits/month).

Run: python3 scripts/fetch_brightdata_docs.py
"""

import os
from pathlib import Path
from firecrawl import Firecrawl

class BrightDataDocFetcher:
    """Scrape Bright Data documentation to markdown for agent use"""
    
    def __init__(self, api_key=None):
        """Initialize with Firecrawl API key"""
        api_key = api_key or os.getenv("FIRECRAWL_API_KEY")
        if not api_key:
            raise ValueError("FIRECRAWL_API_KEY environment variable not set")
        
        self.firecrawl = Firecrawl(api_key=api_key)
        self.docs_dir = Path("agent_knowledge/bright_data")
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        print(f"[fetch_brightdata_docs] Output directory: {self.docs_dir}")
    
    def fetch_docs(self):
        """
        Scrape key Bright Data documentation pages.
        Uses Firecrawl v2 API (new SDK).
        """
        
        docs = [
            ("intro", "https://docs.brightdata.com/introduction"),
            ("serp_api", "https://docs.brightdata.com/scraping-automation/serp-api/introduction"),
            ("web_unlocker", "https://docs.brightdata.com/scraping-automation/web-unlocker/features"),
            ("crawl_api", "https://docs.brightdata.com/scraping-automation/crawl-api/quick-start"),
            ("datasets", "https://docs.brightdata.com/datasets/marketplace/overview"),
            ("mcp_server", "https://docs.brightdata.com/ai/mcp-server"),
            ("proxy_manager", "https://docs.brightdata.com/proxy-networks/proxy-manager/introduction"),
        ]
        
        print(f"\n[fetch_brightdata_docs] Starting to fetch {len(docs)} documentation pages...")
        print(f"[fetch_brightdata_docs] Using Firecrawl v2 API (newer SDK)\n")
        
        for doc_name, url in docs:
            try:
                print(f"[fetch_brightdata_docs] Scraping '{url}'...", end=" ")
                
                # Use the new v2 API: scrape() instead of scrape_url()
                result = self.firecrawl.scrape(
                    url=url,
                    formats=["markdown"]
                )
                
                # Extract markdown from the Document object
                if hasattr(result, 'markdown'):
                    markdown_content = result.markdown
                elif isinstance(result, dict) and 'markdown' in result:
                    markdown_content = result['markdown']
                else:
                    print(f"✗ ERROR: Unexpected response format")
                    continue
                
                # Save to file
                filepath = self.docs_dir / f"{doc_name}.md"
                filepath.write_text(markdown_content)
                
                content_length = len(markdown_content)
                print(f"✓ ({content_length} chars)")
                
            except Exception as e:
                print(f"✗ ERROR scraping '{url}': {e}")
                continue
        
        print(f"\n[fetch_brightdata_docs] ✓ Complete! Documentation saved to {self.docs_dir}")
        print(f"[fetch_brightdata_docs] Files ready for agent consumption via RAG or context injection")
        
        # List files
        files = list(self.docs_dir.glob("*.md"))
        print(f"[fetch_brightdata_docs] {len(files)} markdown files created:")
        for f in files:
            print(f"  - {f.name}")

def main():
    fetcher = BrightDataDocFetcher()
    fetcher.fetch_docs()

if __name__ == "__main__":
    main()

