[Skip to main content](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#content-area)

[Bright Data Docs home page![light logo](https://mintcdn.com/brightdata/ilemiSHw8UogZ13k/logo/light.svg?fit=max&auto=format&n=ilemiSHw8UogZ13k&q=85&s=5e24b7a27fda162bdd65894a43b33869)![dark logo](https://mintcdn.com/brightdata/ilemiSHw8UogZ13k/logo/dark.svg?fit=max&auto=format&n=ilemiSHw8UogZ13k&q=85&s=915f8674c063645e01169d17413062dc)](https://brightdata.com/)

![US](https://d3gk2c5xim1je2.cloudfront.net/flags/US.svg)

English

Search...

Ctrl K

Search...

Navigation

Crawl API

Getting Started

[Welcome](https://docs.brightdata.com/introduction) [Proxy Infrastructure](https://docs.brightdata.com/proxy-networks/introduction) [Web Access APIs](https://docs.brightdata.com/scraping-automation/introduction) [Data Feeds](https://docs.brightdata.com/datasets/introduction) [AI](https://docs.brightdata.com/ai/introduction) [API Reference](https://docs.brightdata.com/api-reference/authentication) [General](https://docs.brightdata.com/general/account/overview) [Integrations](https://docs.brightdata.com/integrations/introduction)

On this page

- [API-Based collection](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#api-based-collection)
- [Query Parameters:](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#query-parameters%3A)
- [Delivery](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#delivery)
- [No-Code Scraper (Control Panel)](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#no-code-scraper-control-panel)

There are two ways to use Crawl API:

1. API-Based collection
2. No-Code collection (via Control Panel)

## [​](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start\#api-based-collection)  API-Based collection

1. [Trigger a data collection](https://docs.brightdata.com/api-reference/rest-api/scraper/asynchronous-requests) job via a simple HTTP POST
2. Specify the URLs and output format
3. Receive a `snapshot_id` to retrieve results later.

Code Example

Copy

```
curl -H "Authorization: Bearer API_KEY" -H "Content-Type: application/json" -d '[{"url":"https://example.com"},{"url":"https://example.com/1"}]' "https://api.brightdata.com/datasets/v3/trigger?dataset_id=<dataset_id>&include_errors=<true/false>&custom_output_fields=<custom_output_fields>"
```

### [​](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start\#query-parameters:)  Query Parameters:

[​](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#param-dataset-id)

dataset\_id

query

required

Your dataset ID (e.g., `gd_m6gjtfmeh43we6cqc`)

[​](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#param-include-errors)

include\_errors

query

default:"true"

include error logs in results

[​](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start#param-custom-output-fields)

custom\_output\_fields

query

`markdown`, `html`, `ld_json`, etc. \Choose the format that best fits your workflow:

markdown

html2text

page\_html

ld\_json

Copy

```
# Main Article Title

This is the introduction paragraph with **bold text** and *italics*.

## Subheading

- List item one
- List item two

> This is a blockquote from the articlesh Code Example

[Link text](https://example.com/more-info)
![Image description](https://example.com/image.jpg)
```

## [​](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start\#delivery)  Delivery

Deliver results to:

- Webhooks
- External storage (S3, GCS, etc.)
- Direct download via API or Control Panel

## [​](https://docs.brightdata.com/scraping-automation/crawl-api/quick-start\#no-code-scraper-control-panel)  No-Code Scraper (Control Panel)

Use our Control Panel to launch crawls without writing a single line of code.
Steps:

1. Open the Crawl API Control Panel
2. Enter the target domain or URLs
3. Choose your output format
4. Start the crawl
5. Download results directly from the dashboard

Was this page helpful?

YesNo

[Overview](https://docs.brightdata.com/scraping-automation/crawl-api/overview) [Product Overview](https://docs.brightdata.com/scraping-automation/easy-scraper/overview)

Ctrl+I

Assistant

Responses are generated using AI and may contain mistakes.