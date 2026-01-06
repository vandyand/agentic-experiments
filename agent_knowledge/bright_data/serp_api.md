[Skip to main content](https://docs.brightdata.com/scraping-automation/serp-api/introduction#content-area)

[Bright Data Docs home page![light logo](https://mintcdn.com/brightdata/ilemiSHw8UogZ13k/logo/light.svg?fit=max&auto=format&n=ilemiSHw8UogZ13k&q=85&s=5e24b7a27fda162bdd65894a43b33869)![dark logo](https://mintcdn.com/brightdata/ilemiSHw8UogZ13k/logo/dark.svg?fit=max&auto=format&n=ilemiSHw8UogZ13k&q=85&s=915f8674c063645e01169d17413062dc)](https://brightdata.com/)

![US](https://d3gk2c5xim1je2.cloudfront.net/flags/US.svg)

English

Search...

Ctrl K

Search...

Navigation

SERP API

Introduction to SERP API

[Welcome](https://docs.brightdata.com/introduction) [Proxy Infrastructure](https://docs.brightdata.com/proxy-networks/introduction) [Web Access APIs](https://docs.brightdata.com/scraping-automation/introduction) [Data Feeds](https://docs.brightdata.com/datasets/introduction) [AI](https://docs.brightdata.com/ai/introduction) [API Reference](https://docs.brightdata.com/api-reference/authentication) [General](https://docs.brightdata.com/general/account/overview) [Integrations](https://docs.brightdata.com/integrations/introduction)

On this page

- [Before you start](https://docs.brightdata.com/scraping-automation/serp-api/introduction#before-you-start)
- [Quickstart](https://docs.brightdata.com/scraping-automation/serp-api/introduction#quickstart)
- [What you’ll get (parsed JSON preview)](https://docs.brightdata.com/scraping-automation/serp-api/introduction#what-you%E2%80%99ll-get-parsed-json-preview)
- [Supported engines and parameters](https://docs.brightdata.com/scraping-automation/serp-api/introduction#supported-engines-and-parameters)
- [Performance](https://docs.brightdata.com/scraping-automation/serp-api/introduction#performance)
- [Get only top 10 results (faster response)](https://docs.brightdata.com/scraping-automation/serp-api/introduction#get-only-top-10-results-faster-response)
- [Sub-1-second response time](https://docs.brightdata.com/scraping-automation/serp-api/introduction#sub-1-second-response-time)
- [When to use asynchronous requests](https://docs.brightdata.com/scraping-automation/serp-api/introduction#when-to-use-asynchronous-requests)
- [Troubleshooting quick hits](https://docs.brightdata.com/scraping-automation/serp-api/introduction#troubleshooting-quick-hits)
- [Next steps](https://docs.brightdata.com/scraping-automation/serp-api/introduction#next-steps)

Collect search engine results at scale without managing proxies, CAPTCHAs, or parsing. Get structured data from Google, Bing, and other search engines in under 1 second.**Perfect for:**

- SEO rank tracking and keyword monitoring
- AI agents performing web search and data enrichment
- Brand protection and ad intelligence
- Competitive market research and price comparison

Pay only for successful delivery.

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#before-you-start)  Before you start

1. Sign in: [https://brightdata.com/cp/start](https://brightdata.com/cp/start)
2. Create a SERP API: [https://brightdata.com/cp/learn\_more/serp-api](https://brightdata.com/cp/learn_more/serp-api)
3. Get your API key: [/api-reference/authentication](https://docs.brightdata.com/api-reference/authentication#how-do-i-authenticate-with-api-key%3F)

New to Bright Data? See the step-by-step guide: [/scraping-automation/serp-api/quickstart](https://docs.brightdata.com/scraping-automation/serp-api/quickstart)

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#quickstart)  Quickstart

A minimal request with cURL. Replace `<BRIGHT_DATA_API_KEY>` and `zone` with your values:

cURL

Node.js

Python

Copy

```
curl -X POST https://api.brightdata.com/request \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <BRIGHT_DATA_API_KEY>" \
  -d '{
    "zone": "YOUR_SERP_API_ZONE",
    "url": "https://www.google.com/search?q=pizza&hl=en&gl=us",
    "format": "raw"
  }'
```

Prefer Markdown output? Set `“data_format”: “markdown”` to receive Markdown SERP structure.

Prefer JSON output? Set query parameter `“brd_json=1”` to receive JSON SERP structure.

[**Run in Postman** \\
\\
Open Postman](https://www.postman.com/bright-data-api/bright-data-api/request/kpq952m/google-search) [**Node.js example** \\
\\
Open repo](https://github.com/luminati-io/bright-data-serp-api-nodejs-project) [**Python example** \\
\\
Open repo](https://github.com/brightdata/bright-data-serp-api-python-project)

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#what-you%E2%80%99ll-get-parsed-json-preview)  What you’ll get (parsed JSON preview)

A compact look at the parsed structure you can expect:

Copy

```
{
  "engine": "google",
  "query": "pizza",
  "results": [\
    {\
      "type": "organic",\
      "position": 1,\
      "title": "Best Pizza Near Me",\
      "url": "https://example.com"\
    }\
  ]
}
```

See the full schema and examples: [/scraping-automation/serp-api/parsed-json-results/parsing-search-results](https://docs.brightdata.com/scraping-automation/serp-api/parsed-json-results/parsing-search-results#expected-parsed-output-when-using-brd-json%3D1)

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#supported-engines-and-parameters)  Supported engines and parameters

- Google, Bing, DuckDuckGo, Yandex, Baidu, Yahoo, Naver
- Engine-specific query parameters:
  - Google: [/scraping-automation/serp-api/query-parameters/google](https://docs.brightdata.com/scraping-automation/serp-api/query-parameters/google)
  - Bing: [/scraping-automation/serp-api/query-parameters/bing](https://docs.brightdata.com/scraping-automation/serp-api/query-parameters/bing)

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#performance)  Performance

### [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#get-only-top-10-results-faster-response)  Get only top 10 results (faster response)

If you only need the top 10 organic results without ads or knowledge panels, add `"data_format": "parsed_light"` for faster response times:

cURL

scrape.js

scrape.py

Copy

```
curl -X POST 'https://api.brightdata.com/request' \
  -H 'Authorization: Bearer <API_KEY>' \
  -H 'Content-Type: application/json' \
  -d '{
    "zone": "<ZONE_NAME>",
    "url": "https://www.google.com/search?q=pizza&hl=en&gl=us",
    "format": "raw",
    "data_format": "parsed_light"
  }'
```

Response Example:

successful JSON response

Copy

```
{
  "organic": [\
    {\
      "link": "https://example.com/pizza",\
      "title": "Best Pizza in NYC - Joe's Pizza",\
      "description": "Family-owned pizzeria serving authentic New York slices since 1975...",\
      "global_rank": 1\
    },\
    {\
      "link": "https://example.com/pizza-guide",\
      "title": "Top 10 Pizza Places in NYC",\
      "description": "Discover the highest-rated pizza restaurants across all five boroughs...",\
      "global_rank": 2,\
      "extensions": [\
        {\
          "type": "site_link",\
          "link": "https://example.com/pizza-guide/brooklyn",\
          "text": "Brooklyn"\
        }\
      ]\
    }\
    // ... 8 more results\
  ]
}
```

### [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#sub-1-second-response-time)  Sub-1-second response time

Get complete SERP results (organic, ads, knowledge panels, and all elements) in **under 1 second** with premium routing infrastructure designed for mission-critical AI applications.**Ideal for:**

- AI agents performing real-time data enrichment
- Multi-step research workflows and fact verification
- Model evaluation and response grounding
- User-facing search applications requiring instant results

Contact your Account Manager or [sales@brightdata.com](mailto:sales@brightdata.com) to request access.

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#when-to-use-asynchronous-requests)  When to use asynchronous requests

Use async for large volumes, slower pages, or long-running queries. This improves reliability and throughput.

- Guide: [/scraping-automation/serp-api/asynchronous-requests](https://docs.brightdata.com/scraping-automation/serp-api/asynchronous-requests)

Targeting non-SERP pages? Use the Unlocker API: [/scraping-automation/web-unlocker](https://docs.brightdata.com/scraping-automation/web-unlocker)

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#troubleshooting-quick-hits)  Troubleshooting quick hits

- **401/403**: Check your API key and zone permissions. See: [/api-reference/authentication](https://docs.brightdata.com/api-reference/authentication)
- **429**: Reduce concurrency or switch to async. See: [/scraping-automation/serp-api/asynchronous-requests](https://docs.brightdata.com/scraping-automation/serp-api/asynchronous-requests)
- **Empty/partial results**: Verify engine-specific parameters (e.g., `hl`, `gl`, `uule`, `location`). See: engine query parameters above.
- **Unexpected results:** This may occur when using non-latin letters. Google search query requests demands encoding the query request in that case.
- **Still stuck?** See FAQs: [/scraping-automation/serp-api/faqs](https://docs.brightdata.com/scraping-automation/serp-api/faqs)

## [​](https://docs.brightdata.com/scraping-automation/serp-api/introduction\#next-steps)  Next steps

[**Send your first request** \\
\\
Open guide](https://docs.brightdata.com/scraping-automation/serp-api/send-your-first-request) [**SERP Pricing & Billing** \\
\\
Open pricing](https://docs.brightdata.com/scraping-automation/serp-api/pricing-and-billing) [**Query parameters (Google)** \\
\\
Open docs](https://docs.brightdata.com/scraping-automation/serp-api/query-parameters/google) [**Parsed JSON results** \\
\\
Open schema](https://docs.brightdata.com/scraping-automation/serp-api/parsed-json-results/parsing-search-results) [**Asynchronous requests** \\
\\
Open guide](https://docs.brightdata.com/scraping-automation/serp-api/asynchronous-requests) [**Quick Start** \\
\\
Open steps](https://docs.brightdata.com/scraping-automation/serp-api/quickstart) [**FAQs** \\
\\
Open FAQs](https://docs.brightdata.com/scraping-automation/serp-api/faqs)

Was this page helpful?

YesNo

[Best Practices](https://docs.brightdata.com/scraping-automation/web-unlocker/troubleshooting) [Quick Start](https://docs.brightdata.com/scraping-automation/serp-api/quickstart)

Ctrl+I

Assistant

Responses are generated using AI and may contain mistakes.