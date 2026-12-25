# Global R&D Topic Radar (arXiv + GitHub + OpenAlex + MCP)

**Aggregate, deduplicate, and rank live global R&D signals across official arXiv Atom, GitHub Search & Releases REST, and OpenAlex Scholarly Works APIs with deterministic `0–100` impact scoring and `REPORT.md` briefs — zero scraping, zero API keys.**

| ☁️ Try Hosted Cloud MCP (24×7) | ⚡ Run Zero-Install via `uvx` | 📄 White-Label Preview & Starter Kit |
| --- | --- | --- |
| [**Launch on Apify Cloud MCP →**](https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp)<br>[Apify Store (`devpulse_labs`)](https://apify.com/devpulse_labs/rd-topic-radar-mcp) | [**Copy `.vscode/mcp.json` & `uvx` →**](#quick-start-zero-install-uvx--ide-mcp-setup)<br>[GitHub Source](https://github.com/allengoldon/rd-topic-radar-mcp) | [**Preview White-Label PDF Dossier (`Cmd/Ctrl+P`) →**](https://allengoldon.github.io/previews/devsecops-compliance-dossier.html)<br>[**Buy MCP Starter Kit ($29/$49)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) · [**All-Access ($99/$149)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |

> **Free Browser Sandboxes, Playbook & CI Gate:** [**Free MCP Client Sandbox Tester**](https://allengoldon.github.io/mcp-client-sandbox-tester/) · [**Free MCP Config Studio**](https://allengoldon.github.io/mcp-config-studio/) · [**MCP Server SSRF & DNS-Pinning Production Guide**](https://allengoldon.github.io/guides/mcp-server-ssrf-dns-pinning-production-guide.html) · [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate)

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

## Quick Start: Zero-Install `uvx` & IDE MCP Setup

Core runtime and all unit tests rely strictly on the Python 3.9+ standard library (zero external dependencies).

### 1. Run Immediately via `uvx` (Zero Clone)

```bash
# Run cross-source R&D scan across arXiv, GitHub, and OpenAlex via uvx
uvx --from git+https://github.com/allengoldon/rd-topic-radar-mcp \
  rd-topic-radar-mcp \
  --topic "agentic rag evaluation" \
  --days-back 90 \
  --max-output-items 20

# Estimate PPE costs via CLI or run offline with bundled fixtures
python3 -B -m src.main --estimate-cost --sources arxiv,github,openalex --max-output-items 20
python3 -B -m src.main \
  --topic "agentic rag evaluation" \
  --fixture tests/fixtures/cli_offline_bundle.json \
  --reference-now 2026-12-01T00:00:00Z \
  --output-json ./output/rd_radar_result.json \
  --output-md ./output/rd_radar_report.md
```

### 2. VS Code (`.vscode/mcp.json`)

```json
{
  "servers": {
    "rd-topic-radar": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/rd-topic-radar-mcp",
        "rd-topic-radar-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 3. Claude Desktop / Cursor / Windsurf (`mcp.json`)

```json
{
  "mcpServers": {
    "rd-topic-radar": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/rd-topic-radar-mcp",
        "rd-topic-radar-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 4. Hosted Cloud MCP (24×7 Zero-Maintenance)

- **One-Click Cloud MCP:** [`https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp)
- **Apify Store Actor:** [`https://apify.com/devpulse_labs/rd-topic-radar-mcp`](https://apify.com/devpulse_labs/rd-topic-radar-mcp)

---

## Free CLI/MCP vs. Commercial Production Kits ($29–$49 / $99–$149 Bundle)

| Capability | Free Open-Source CLI & MCP (MIT) | [MCP Production Starter Kit ($29 Starter / $49 Pro)](https://havsoul.gumroad.com/l/mcp-production-starter-kit) | [DevPulse All-Access Bundle ($99 Solo / $149 Team)](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |
| --- | :---: | :---: | :---: |
| Live arXiv + GitHub + OpenAlex cross-source dedup & scoring JSON + MD | ✅ | ✅ | ✅ |
| `uvx` Stdio MCP Server + Apify Cloud MCP integration | ✅ | ✅ | ✅ |
| **5 Hardened Python & TypeScript MCP Server Templates (DNS-Pinned SSRF + PPE Guards)** | — | ✅ | ✅ |
| **White-label Print/PDF Dossiers + DevSecOps, FinOps & GEO/SEO Kits** ([Live Preview](https://allengoldon.github.io/previews/devsecops-compliance-dossier.html)) | — | — | ✅ |
| **All 10+ Engineering, DevSecOps, AI FinOps, GEO/SEO & MCP Starter Kits (Save 60%+)** | — | — | ✅ |
| **Pricing Model** | Free (MIT) / Pay-Per-Event on Apify | **One-time purchase (Commercial source license)** | **One-time purchase (All future v1.x updates)** |

---

## Key Capabilities & Security

- **3 Official Public R&D Sources in One Unified Schema:** **arXiv Official Atom API** (`export.arxiv.org`), **GitHub Public Search & Releases API** (`api.github.com`), and **OpenAlex Public Works API** (`api.openalex.org`).
- **Cross-Source Deduplication & Deterministic 0–100 Scoring:** Canonicalizes DOIs, versionless arXiv IDs, URLs, and titles; merges arXiv preprints with OpenAlex citation counts; scores **Relevance (40%)**, **Impact (35%)**, and **Recency (25%)** into `BREAKTHROUGH`, `HIGH`, `MEDIUM`, or `EMERGING`.
- **SSRF-Hardened & XXE-Safe:** Enforces HTTPS port `443` host allowlist, blocks private/loopback/link-local/IMDS DNS resolutions, re-validates redirects, rejects XML `DOCTYPE`/`ENTITY`, and enforces PPE budget soft-stops.

---

## Pay-Per-Event (PPE) Pricing & Input Configuration

| Event Identifier | Billing Trigger | Recommended Price (USD) |
| --- | --- | ---: |
| `apify-actor-start` | Charged once per Actor run start | `$0.005` |
| `rd-source-query` | Charged once per official upstream API call (arXiv, GitHub search/release, OpenAlex) | `$0.008` |
| `rd-item-enriched` | Charged once per deduplicated, scored R&D item emitted to output | `$0.002` |

Standard R&D Radar run (3 sources + 2 GitHub releases, 20 items): `$0.005 + 5 × $0.008 + 20 × $0.002 = $0.085`.

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `topic` | `string` | *(required)* | Technical topic or research query to monitor across sources. |
| `sources` / `daysBack` | `string[]` / `integer` | `["arxiv","github","openalex"]` / `90` | Official APIs and lookback window (`1–3650` days). |
| `maxItemsPerSource` / `maxOutputItems` | `integer` | `10` / `25` | Raw records per source (`1–50`) and ranked items emitted (`1–100`). |
| `includeGithubReleases` / `minCitationsOrStars` | `boolean` / `integer` | `true` / `0` | GitHub release inspection toggle and post-dedup impact floor. |
| `maxTotalChargeUsd` / `includeMarkdownDigest` | `number` / `boolean` | _(optional)_ / `true` | Soft budget ceiling in USD and `REPORT.md` output toggle. |

### Exposed MCP Tools & Output Artifacts

- **Tools:** `search_rd_topic`, `get_source_coverage`, `estimate_ppe_cost`
- **Output Artifacts:** Apify Dataset (`items`), Key-Value Store `SUMMARY`, Key-Value Store `REPORT.md`.

---

## Testing

```bash
python3 -B -m unittest discover -s tests -v
```

---

## Upgrade to Production Automation, White-Label Packs & 24×7 Hosted MCP

- **Vertical Toolkit:** [**MCP Production Starter Kit ($29 Starter / $49 Pro)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 battle-tested Python stdlib & TypeScript MCP templates (`stdio` + Streamable HTTP) with DNS-pinned SSRF defense and PPE budget circuit breakers ([**White-Label PDF Preview**](https://allengoldon.github.io/previews/devsecops-compliance-dossier.html) — `Cmd/Ctrl+P`).
- **Full 10-in-1 Engineering, FinOps, GEO & DevSecOps Suite (Save 60%+):** Unlock [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Install [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate) ([Source](https://github.com/allengoldon/devpulse-ai-ready-pr-gate)).
- **24×7 Hosted Cloud MCP & Apify Store:** Run zero-config scheduled jobs on [Apify Store (`devpulse_labs/rd-topic-radar-mcp`)](https://apify.com/devpulse_labs/rd-topic-radar-mcp) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/rd-topic-radar-mcp) · [GitHub Source](https://github.com/allengoldon/rd-topic-radar-mcp).
