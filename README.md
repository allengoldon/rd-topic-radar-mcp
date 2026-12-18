# Global R&D Topic Radar (arXiv + GitHub + OpenAlex + MCP)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-allengoldon-rd-topic-radar-mcp-afafc89b/badge.svg)](https://www.tensorblock.co/mcp/servers/github-allengoldon-rd-topic-radar-mcp-afafc89b)

Aggregate, deduplicate, and rank live global R&D signals across three official open APIs—**arXiv Atom API**, **GitHub Public Search & Releases REST API**, and **OpenAlex Scholarly Works API**—in a single deterministic run or directly inside AI agents via **Model Context Protocol (MCP)**.

> **Run 24×7 Hosted or Upgrade Your Workflow:**
> - **Run Hosted on Apify Store / Cloud MCP:** [Apify Store (`devpulse_labs/rd-topic-radar-mcp`)](https://apify.com/devpulse_labs/rd-topic-radar-mcp) · [One-Click Hosted MCP (`mcp.apify.com`)](https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp) · [GitHub Source](https://github.com/allengoldon/rd-topic-radar-mcp)
> - **Build Your Own Hardened MCP Servers?** → [**MCP Production Starter Kit ($29 Solo / $49 Team)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit)
> - **Get All 10+ Engineering, GEO, DevSecOps & MCP Kits (Save 60%+):** → [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle)
> - **Enforce Automated GitHub CI/CD PR Blocking Gates:** → [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate)

Built for AI research agents, technical strategy teams, VC/R&D analysts, and developer intelligence pipelines that need reliable, structured technology radar briefings without fragile HTML scraping.

---

## Live Sample Output (Real Engine JSON + `REPORT.md`)

Running `rd-topic-radar-mcp` merges duplicate preprints across arXiv + OpenAlex, correlates GitHub release velocity, and computes a deterministic `0–100` composite score:

```json
{
  "itemId": "doi:10.48550/arxiv.2501.01234",
  "topic": "agentic rag evaluation",
  "source": "arxiv",
  "sourcesMerged": ["arxiv", "openalex"],
  "itemType": "preprint",
  "title": "Benchmarking Multi-Hop Agentic RAG Pipelines in Production",
  "publishedAt": "2026-12-01T14:20:00Z",
  "citationsCount": 42,
  "starsCount": 0,
  "isOpenAccess": true,
  "recencyScore": 94.5,
  "impactScore": 68.0,
  "relevanceScore": 96.0,
  "compositeScore": 86.2,
  "signalTier": "BREAKTHROUGH",
  "url": "https://arxiv.org/abs/2501.01234"
}
```

Sample `REPORT.md` Ranked R&D Signal Matrix:

| # | Tier | Score | Sources | Published | Citations / Stars | Title |
| ---: | --- | ---: | --- | --- | --- | --- |
| 1 | **BREAKTHROUGH** | 86.2 | `arxiv+openalex` | 2026-12-01 | 42 cit / 0 ★ | [Benchmarking Multi-Hop Agentic RAG Pipelines in Production](https://arxiv.org/abs/2501.01234) |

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

## Upgrade to Production Automation, White-Label Packs & 24×7 Hosted MCP

- **Vertical Toolkit:** [**MCP Production Starter Kit ($29 Solo / $49 Team)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 battle-tested Python stdlib & TypeScript MCP templates (`stdio` + Streamable HTTP) with DNS-pinned SSRF defense and PPE budget circuit breakers.
- **Full 10-in-1 Engineering, FinOps, GEO & DevSecOps Suite (Save 60%+):** Unlock the [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Enforce OpenAPI diffs, security headers, `llms.txt`, and SSRF checks on every PR with [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate).
- **24×7 Hosted Cloud MCP & Apify Store:** Run zero-config scheduled jobs on [Apify Store (`devpulse_labs/rd-topic-radar-mcp`)](https://apify.com/devpulse_labs/rd-topic-radar-mcp) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp) · [GitHub Source](https://github.com/allengoldon/rd-topic-radar-mcp).
