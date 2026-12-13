# Global R&D Topic Radar (arXiv + GitHub + OpenAlex + MCP)

**Quick Try (Zero-Clone):** `uvx --from git+https://github.com/allengoldon/rd-topic-radar-mcp rd-topic-radar-mcp --mcp` *(run `--help` for CLI flags, or `pip install git+https://github.com/allengoldon/rd-topic-radar-mcp`)*

Aggregate, deduplicate, and rank live global R&D signals across three official open APIs—**arXiv Atom API**, **GitHub Public Search & Releases REST API**, and **OpenAlex Scholarly Works API**—in a single deterministic run or directly inside AI agents via **Model Context Protocol (MCP)**.

Built for AI research agents, technical strategy teams, VC/R&D analysts, and developer intelligence pipelines that need reliable, structured technology radar briefings without fragile HTML scraping.

---

## Key Capabilities

- **3 Official Public R&D Sources in One Unified Schema**
  - **arXiv Official Atom API**: Fresh preprints, abstracts, authors, arXiv IDs, DOIs, and category taxonomies.
  - **GitHub Public Search & Releases API**: Active open-source repositories, star/fork traction, topics, SPDX licenses, and recent official release notes.
  - **OpenAlex Public Works API**: Citation velocity (`cited_by_count`), DOIs, reconstructed abstracts, open-access links, and cross-linked arXiv identifiers.
- **Cross-Source Deduplication & Enrichment**
  - Canonicalizes DOIs, versionless arXiv IDs, URLs (stripping tracking parameters), and normalized titles.
  - Automatically merges duplicate records across arXiv and OpenAlex—combining fresh preprint metadata with live OpenAlex citation counts and awarding a cross-source verification signal.
- **Deterministic Multi-Factor Scoring (0–100)**
  - Transparent, reproducible formula combining **Relevance (40%)**, **Impact (35%)**, and **Recency (25%)**, assigning every item a clear signal tier: `BREAKTHROUGH`, `HIGH`, `MEDIUM`, or `EMERGING`.
- **Dual Output: Structured Dataset + Executive Markdown Brief**
  - Saves normalized records to the Apify Dataset, run telemetry & PPE accounting to Key-Value Store `SUMMARY`, and a clean Markdown digest to `REPORT.md`.
- **Pay-Per-Event (PPE) Budget Soft-Stop**
  - Respects `maxTotalChargeUsd` and Apify's `ACTOR_MAX_TOTAL_CHARGE_USD` ceiling, performing a graceful soft-stop before exceeding your budget while preserving already collected items.
- **Native JSON-RPC 2.0 MCP Server**
  - Exposes `search_rd_topic`, `get_source_coverage`, and `estimate_ppe_cost` for Claude Desktop, Cursor, n8n, and custom AI agent workflows.

---

## Compliance, Security & Zero-Scraping Guarantee

- **100% Official Open Public APIs**: Connects strictly to `export.arxiv.org`, `api.github.com`, and `api.openalex.org`.
- **Zero Anti-Bot Bypass / Zero PII Collection**: No headless browser automation, no CAPTCHA bypassing, no paywall circumvention, no authenticated scraping, and no personal contact harvesting.
- **SSRF-Hardened HTTPS Client**: Enforces HTTPS-only requests on port 443, strict public host allowlisting, DNS IP validation blocking private/loopback/link-local/cloud-metadata addresses, redirect target re-validation, and XML `DOCTYPE`/`ENTITY` rejection.

---

## Input Configuration

```json
{
  "topic": "agentic rag evaluation",
  "sources": ["arxiv", "github", "openalex"],
  "daysBack": 90,
  "maxItemsPerSource": 10,
  "maxOutputItems": 25,
  "includeGithubReleases": true,
  "githubRepos": [],
  "minCitationsOrStars": 0,
  "openalexMailto": "",
  "maxTotalChargeUsd": 0.15,
  "requestTimeoutSec": 20,
  "includeMarkdownDigest": true
}
```

### Input Fields

| Field | Type | Default | Description |
|---|---|---|---|
| `topic` | `string` | *(required)* | Technical topic or research query to monitor across sources. |
| `sources` | `string[]` | `["arxiv", "github", "openalex"]` | Official APIs to query. |
| `daysBack` | `integer` | `90` | Lookback window in days (`1–3650`) for filtering and recency decay. |
| `maxItemsPerSource` | `integer` | `10` | Max raw records fetched per API (`1–50`). |
| `maxOutputItems` | `integer` | `25` | Max deduplicated & ranked items emitted (`1–100`). |
| `includeGithubReleases` | `boolean` | `true` | Inspect latest releases for top matched GitHub repositories (up to 3 + explicit `githubRepos`). |
| `githubRepos` | `string[]` | `[]` | Explicit public `owner/repo` repositories to inspect for recent releases. |
| `minCitationsOrStars` | `integer` | `0` | Optional post-dedup minimum citation or star count filter. |
| `openalexMailto` | `string` | `""` | Optional email for OpenAlex's official polite pool parameter. |
| `maxTotalChargeUsd` | `number` | *(optional)* | Soft budget ceiling in USD; gracefully caps queries/items before exceeding limit. |
| `requestTimeoutSec` | `integer` | `20` | Per-request HTTPS timeout (`3–60` seconds). |
| `includeMarkdownDigest` | `boolean` | `true` | Persist an executive Markdown brief to Key-Value Store `REPORT.md`. |

---

## Output Artifacts

1. **Dataset (`items`)**: Standardized JSON items matching `.actor/dataset_schema.json`, including `itemId`, `source`, `sourcesMerged`, `itemType`, `title`, `url`, `publishedAt`, `authorsOrOwner`, `summary`, `tags`, `doi`, `arxivId`, `repoFullName`, `releaseTag`, `citationsCount`, `starsCount`, `forksCount`, `recencyScore`, `impactScore`, `relevanceScore`, `compositeScore`, and `signalTier`.
2. **Key-Value Store (`SUMMARY`)**: Execution metrics, per-source status, deduplication counts, tier breakdown, and exact PPE billing ledger.
3. **Key-Value Store (`REPORT.md`)**: Ready-to-share Markdown briefing with executive KPI table, ranked signal matrix, and detailed intelligence cards.

---

## Pay-Per-Event (PPE) Pricing

Designed for transparent, predictable unit economics with zero monthly lock-in:

| Event Identifier | Billing Trigger | Recommended Price (USD) |
|---|---|---:|
| `apify-actor-start` | Charged once per Actor run start | `$0.005` |
| `rd-source-query` | Charged once per official upstream API call (arXiv, GitHub search/release, OpenAlex) | `$0.008` |
| `rd-item-enriched` | Charged once per deduplicated, scored R&D item emitted to output | `$0.002` |

### Sample Run Cost Estimates

| Scenario | Source Queries | Emitted Items | Estimated Total |
|---|---:|---:|---:|
| Quick Topic Pulse (3 sources, no release lookups, 10 items) | 3 | 10 | `$0.049` |
| Standard R&D Radar (3 sources + 2 GitHub releases, 20 items) | 5 | 20 | `$0.085` |
| Deep Cross-Source Sweep (3 sources + 3 releases, 25 items) | 6 | 25 | `$0.103` |

Set `maxTotalChargeUsd` (or configure Apify's run spending limit) to enforce a strict soft-stop ceiling.

---

## Model Context Protocol (MCP) Integration

This package includes a zero-dependency standard **JSON-RPC 2.0 stdio MCP Server** (`python3 -m src.mcp_server`) as well as compatibility with Apify's hosted MCP Server endpoint.

### Exposed MCP Tools

1. **`search_rd_topic`** — Run a cross-source R&D scan across arXiv, GitHub, and OpenAlex with deduplication, scoring, and Markdown digest.
2. **`get_source_coverage`** — Inspect official API endpoints, compliance rules, and extracted signal metadata.
3. **`estimate_ppe_cost`** — Compute pre-run minimum, typical, and maximum PPE cost ceilings before executing queries.

### Claude Desktop / Cursor Local MCP Configuration

```json
{
  "mcpServers": {
    "rd-topic-radar": {
      "command": "python3",
      "args": ["-m", "src.mcp_server"],
      "cwd": "./rd-topic-radar-mcp"
    }
  }
}
```

### Example MCP `tools/call` Payload

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "search_rd_topic",
    "arguments": {
      "topic": "agentic rag evaluation",
      "sources": ["arxiv", "github", "openalex"],
      "daysBack": 60,
      "maxOutputItems": 15,
      "maxTotalChargeUsd": 0.10
    }
  }
}
```

---

## Local CLI & Offline Verification

Core runtime and all unit tests rely strictly on the Python 3.9+ standard library (zero external packages required locally).

### Run Offline End-to-End CLI with Bundled Fixtures

```bash
python3 -B -m src.main \
  --topic "agentic rag evaluation" \
  --fixture tests/fixtures/cli_offline_bundle.json \
  --reference-now 2026-12-01T00:00:00Z \
  --output-json ./output/rd_radar_result.json \
  --output-md ./output/rd_radar_report.md
```

### Estimate PPE Costs via CLI

```bash
python3 -B -m src.main --estimate-cost --sources arxiv,github,openalex --max-output-items 20
```

### Run Full Offline Unit Test Suite

```bash
python3 -B -m unittest discover -s tests -v
```

---

## Hosted Cloud MCP & Companion DevPulse Labs Tools

- **Run Hosted on Apify Store:** [Apify Actor (`devpulse_labs/rd-topic-radar-mcp`)](https://apify.com/devpulse_labs/rd-topic-radar-mcp) — Pay-Per-Event pricing with a free tier.
- **One-Click Hosted MCP Endpoint:** [`https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp) *(connect Claude Desktop, Cursor, or Windsurf using your Apify API token via `@apify/actors-mcp-server`).*
- **Build Your Own Hardened MCP Servers:** [**MCP Server & AI Agent Guardrail Production Starter Kit (`$29` Starter / `$49` Pro)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 Python stdlib & TypeScript ESM `stdio` + Streamable HTTP templates with SSRF DNS-pinning, token-bucket rate limiting, prompt-injection quarantine, and micro-USD budget circuit breakers.
- **Clip Web Tables & Technical Docs Offline:** [**Web Table & Docs Clipper Pro (`$19` Personal / `$49` Team)**](https://havsoul.gumroad.com/l/web-table-docs-clipper-pro) — 100% client-side Chrome extension (`connect-src 'none'`) exporting HTML tables (`colspan`/`rowspan`) & docs to GFM Markdown, deduplicated JSON, and Excel-safe UTF-8 CSV.
- **Audit Websites for AI Search (GEO/SEO):** [**AI Search GEO/SEO Agency Delivery Kit (`$29` Solo / `$59` Agency)**](https://havsoul.gumroad.com/l/ai-geo-audit-agency-kit) + free browser [**DevPulse GEO Tools (`llms.txt`, 14 AI Bots `robots.txt` & JSON-LD)**](https://allengoldon.github.io/llms-txt-geo-tools/).
- **Save 60%+ With the Flagship Bundle:** [**DevPulse All-Access Bundle (`$99` Solo / `$149` Agency Unlimited)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) **(`LIVE!`)** — flagship B2B engineering kits + Unified Audit Runner + All-18 Live Apify MCP Enterprise Bridge.
- **Full Ecosystem Hub:** Explore all 24 MCP servers (18 live on Apify), 13 live Gumroad packs, 16 zero-upload browser suites, 2 live Chrome Web Store extensions, and 1 GitHub Action at [github.com/allengoldon](https://github.com/allengoldon).
