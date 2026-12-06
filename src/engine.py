"""Cross-source aggregation, deduplication, deterministic scoring, and Markdown reporting engine."""

from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import urllib.parse

from .billing import (
    EVENT_ACTOR_START,
    EVENT_ITEM_ENRICHED,
    EVENT_SOURCE_QUERY,
    PPEBillingGuard,
)
from .fetcher import FetchError, SSRFProtectionError, SafeHttpClient
from .models import (
    RDItem,
    RDQueryConfig,
    RadarRunResult,
    SourceExecutionStats,
    format_iso_utc,
    parse_iso_datetime,
    utc_now_iso,
)
from .sources import (
    ARXIV_API_ENDPOINT,
    GITHUB_REPO_RELEASES_TEMPLATE,
    GITHUB_SEARCH_REPOS_ENDPOINT,
    OPENALEX_WORKS_ENDPOINT,
    build_arxiv_query_url,
    build_github_releases_url,
    build_github_search_url,
    build_openalex_query_url,
    get_github_headers,
    normalize_arxiv_id,
    normalize_doi,
    parse_arxiv_atom,
    parse_github_releases,
    parse_github_search_repos,
    parse_openalex_works,
)

NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
TRACKING_PARAMS = frozenset(
    {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref", "source"}
)
STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "into",
        "onto",
        "that",
        "this",
        "over",
        "using",
        "based",
        "via",
        "towards",
        "toward",
        "study",
        "analysis",
        "approach",
        "method",
        "system",
        "framework",
        "model",
        "models",
    }
)


def normalize_title(title: str) -> str:
    """Normalize title into lowercase alphanumeric space-separated tokens for dedup."""
    if not title:
        return ""
    return NON_ALNUM_RE.sub(" ", title.lower()).strip()


def normalize_url(url: str) -> str:
    """Canonicalize URL for deduplication across mirrors and tracking query strings."""
    if not url:
        return ""
    raw = url.strip()
    arxiv_id = normalize_arxiv_id(raw)
    if arxiv_id and "arxiv.org" in raw.lower():
        return f"https://arxiv.org/abs/{arxiv_id}"
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    if host == "github.com" and path.endswith(".git"):
        path = path[:-4]
    query_pairs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS
    ]
    query_pairs.sort()
    query_str = urllib.parse.urlencode(query_pairs)
    scheme = parsed.scheme.lower() or "https"
    if scheme == "http":
        scheme = "https"
    normalized = f"{scheme}://{host}{path}"
    if query_str:
        normalized = f"{normalized}?{query_str}"
    return normalized


def _identity_keys(item: RDItem) -> List[str]:
    keys: List[str] = []
    doi = normalize_doi(item.doi)
    if doi:
        keys.append(f"doi:{doi}")
    arxiv_id = normalize_arxiv_id(item.arxiv_id) or normalize_arxiv_id(item.url)
    if arxiv_id:
        keys.append(f"arxiv:{arxiv_id}")
    if item.item_type == "release" and item.repo_full_name and item.release_tag:
        keys.append(
            f"release:{item.repo_full_name.lower()}@{item.release_tag.lower()}"
        )
    canonical_url = normalize_url(item.url)
    if canonical_url:
        keys.append(f"url:{canonical_url}")
    norm_title = normalize_title(item.title)
    if len(norm_title) >= 16 and item.item_type != "release":
        keys.append(f"title:{norm_title}")
    return keys


def _merge_unique_str_list(first: Sequence[str], second: Sequence[str], limit: int = 12) -> List[str]:
    merged: List[str] = []
    seen = set()
    for val in list(first) + list(second):
        cleaned = str(val).strip()
        lowered = cleaned.lower()
        if cleaned and lowered not in seen:
            seen.add(lowered)
            merged.append(cleaned)
        if len(merged) >= limit:
            break
    return merged


def _earlier_iso(first: str, second: str) -> str:
    dt1 = parse_iso_datetime(first)
    dt2 = parse_iso_datetime(second)
    if dt1 and dt2:
        return format_iso_utc(min(dt1, dt2))
    return first or second


def _later_iso(first: str, second: str) -> str:
    dt1 = parse_iso_datetime(first)
    dt2 = parse_iso_datetime(second)
    if dt1 and dt2:
        return format_iso_utc(max(dt1, dt2))
    return first or second


def merge_items(primary: RDItem, incoming: RDItem) -> RDItem:
    """Merge duplicate cross-source records while preserving richest metadata."""
    merged_sources = _merge_unique_str_list(
        primary.sources_merged, incoming.sources_merged, limit=8
    )

    best_summary = primary.summary
    if len(incoming.summary) > len(best_summary) and not incoming.summary.startswith(
        "Scholarly work indexed in OpenAlex"
    ):
        best_summary = incoming.summary
    elif not best_summary:
        best_summary = incoming.summary

    best_title = primary.title
    if len(incoming.title) > len(best_title) and primary.source == "openalex":
        best_title = incoming.title

    best_url = primary.url
    if not best_url or ("openalex.org/" in best_url and incoming.url and "openalex.org/" not in incoming.url):
        best_url = incoming.url

    return RDItem(
        item_id=primary.item_id,
        topic=primary.topic,
        source=primary.source,
        sources_merged=merged_sources,
        item_type=primary.item_type,
        title=best_title,
        url=best_url,
        published_at=_earlier_iso(primary.published_at, incoming.published_at),
        updated_at=_later_iso(primary.updated_at, incoming.updated_at),
        authors_or_owner=_merge_unique_str_list(
            primary.authors_or_owner, incoming.authors_or_owner, limit=12
        ),
        summary=best_summary,
        tags=_merge_unique_str_list(primary.tags, incoming.tags, limit=12),
        doi=normalize_doi(primary.doi) or normalize_doi(incoming.doi),
        arxiv_id=normalize_arxiv_id(primary.arxiv_id) or normalize_arxiv_id(incoming.arxiv_id),
        repo_full_name=primary.repo_full_name or incoming.repo_full_name,
        release_tag=primary.release_tag or incoming.release_tag,
        citations_count=max(primary.citations_count, incoming.citations_count),
        stars_count=max(primary.stars_count, incoming.stars_count),
        forks_count=max(primary.forks_count, incoming.forks_count),
        is_open_access=bool(primary.is_open_access or incoming.is_open_access),
        fetched_at=primary.fetched_at or incoming.fetched_at,
    )


def deduplicate_items(items: Sequence[RDItem]) -> Tuple[List[RDItem], int]:
    """Deduplicate items across DOI, arXiv ID, canonical URL, and normalized title."""
    canonical: List[RDItem] = []
    key_to_idx: Dict[str, int] = {}
    merged_count = 0

    for item in items:
        keys = _identity_keys(item)
        matched_idx: Optional[int] = None
        for key in keys:
            if key in key_to_idx:
                matched_idx = key_to_idx[key]
                break

        if matched_idx is None:
            idx = len(canonical)
            canonical.append(item)
            for key in keys:
                key_to_idx[key] = idx
        else:
            merged_item = merge_items(canonical[matched_idx], item)
            canonical[matched_idx] = merged_item
            merged_count += 1
            for key in _identity_keys(merged_item):
                key_to_idx[key] = matched_idx

    return canonical, merged_count


def _topic_keywords(topic: str) -> List[str]:
    tokens = [tok for tok in NON_ALNUM_RE.split(topic.lower()) if len(tok) >= 2]
    filtered = [tok for tok in tokens if tok not in STOP_WORDS]
    return filtered or tokens


def score_item(
    item: RDItem,
    topic: str,
    days_back: int,
    reference_now: datetime,
) -> RDItem:
    """Assign deterministic recency, impact, relevance, and composite scores."""
    # 1. Recency score (exponential decay anchored to lookback window)
    pub_dt = parse_iso_datetime(item.published_at) or parse_iso_datetime(item.updated_at)
    if pub_dt is None:
        recency_score = 35.0
    else:
        age_days = max(0.0, (reference_now - pub_dt).total_seconds() / 86400.0)
        half_life = max(7.0, float(days_back) * 0.35)
        recency_score = 100.0 * math.exp(-math.log(2.0) * age_days / half_life)
    recency_score = round(max(0.0, min(100.0, recency_score)), 2)

    # 2. Impact score (log-scaled citations/stars + release/preprint/cross-source signals)
    citation_component = (
        min(100.0, (math.log1p(max(0, item.citations_count)) / math.log1p(500.0)) * 100.0)
        if item.citations_count > 0
        else 0.0
    )
    star_component = (
        min(100.0, (math.log1p(max(0, item.stars_count)) / math.log1p(5000.0)) * 100.0)
        if item.stars_count > 0
        else 0.0
    )
    fork_bonus = (
        min(15.0, (math.log1p(max(0, item.forks_count)) / math.log1p(1000.0)) * 15.0)
        if item.forks_count > 0
        else 0.0
    )

    base_impact = max(citation_component, star_component)
    if base_impact == 0.0 and item.source == "arxiv":
        # Fresh arXiv preprints typically start at 0 citations; grant fair preprint baseline
        base_impact = 28.0 + (6.0 if item.doi else 0.0) + (4.0 if len(item.tags) >= 2 else 0.0)
    elif base_impact == 0.0 and item.item_type == "release":
        base_impact = 32.0

    release_bonus = 12.0 if item.item_type == "release" else 0.0
    cross_source_bonus = 15.0 if len(item.sources_merged) >= 2 else 0.0
    oa_bonus = 3.0 if item.is_open_access and item.item_type in ("paper", "preprint") else 0.0

    impact_score = round(
        max(
            0.0,
            min(
                100.0,
                base_impact + fork_bonus + release_bonus + cross_source_bonus + oa_bonus,
            ),
        ),
        2,
    )

    # 3. Relevance score (phrase + weighted token coverage across title, tags, summary)
    norm_topic = normalize_title(topic)
    keywords = _topic_keywords(topic)
    norm_title_str = normalize_title(item.title)
    norm_summary_str = normalize_title(item.summary)
    norm_tags_str = normalize_title(" ".join(item.tags))

    phrase_bonus = 0.0
    if norm_topic and norm_topic in norm_title_str:
        phrase_bonus = 40.0
    elif norm_topic and norm_topic in norm_summary_str:
        phrase_bonus = 22.0

    if keywords:
        title_hits = sum(1 for kw in keywords if kw in norm_title_str) / len(keywords)
        tag_hits = sum(1 for kw in keywords if kw in norm_tags_str) / len(keywords)
        summary_hits = sum(1 for kw in keywords if kw in norm_summary_str) / len(keywords)
        token_score = 65.0 * (0.55 * title_hits + 0.20 * tag_hits + 0.25 * summary_hits)
    else:
        token_score = 50.0

    relevance_score = round(max(10.0, min(100.0, phrase_bonus + token_score)), 2)

    # 4. Weighted composite score & tier classification
    composite = round(
        max(
            0.0,
            min(
                100.0,
                0.40 * relevance_score + 0.35 * impact_score + 0.25 * recency_score,
            ),
        ),
        2,
    )

    if composite >= 78.0:
        tier = "BREAKTHROUGH"
    elif composite >= 60.0:
        tier = "HIGH"
    elif composite >= 40.0:
        tier = "MEDIUM"
    else:
        tier = "EMERGING"

    item.recency_score = recency_score
    item.impact_score = impact_score
    item.relevance_score = relevance_score
    item.composite_score = composite
    item.signal_tier = tier
    return item


def _escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def generate_markdown_report(result: RadarRunResult) -> str:
    """Generate a deterministic, human- and AI-agent-ready Markdown R&D briefing."""
    tiers = result.tier_counts()
    billing = result.billing
    budget_label = (
        f"${billing.budget_limit_usd:.4f}"
        if billing.budget_limit_usd is not None
        else "Unbounded"
    )
    budget_status = (
        "Soft-stopped at budget cap" if billing.budget_exhausted else "Within budget"
    )

    lines: List[str] = [
        f"# Global R&D Topic Radar — {result.topic}",
        "",
        f"> Generated at `{result.generated_at}` using official public APIs (arXiv Atom, GitHub REST, OpenAlex Works).",
        "",
        "## Executive Overview",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Topic | {_escape_md_cell(result.topic)} |",
        f"| Sources Requested | {', '.join(result.sources_requested)} |",
        f"| Raw Records Collected | {result.raw_total_count} |",
        f"| Cross-Source Duplicates Merged | {result.dedup_merged_count} |",
        f"| Final Emitted Intelligence Items | {len(result.items)} |",
        f"| Signal Tiers | BREAKTHROUGH: {tiers['BREAKTHROUGH']} / HIGH: {tiers['HIGH']} / MEDIUM: {tiers['MEDIUM']} / EMERGING: {tiers['EMERGING']} |",
        f"| PPE Charged / Cap | ${billing.total_charged_usd:.4f} / {budget_label} ({budget_status}) |",
        "",
        "## Source Execution Telemetry",
        "",
        "| Source | Status | Queries | Raw Items | Notes |",
        "|---|---|---:|---:|---|",
    ]

    for stat in result.source_stats:
        note = _escape_md_cell(stat.error or stat.endpoint or "OK")
        lines.append(
            f"| `{stat.source}` | `{stat.status}` | {stat.queries_executed} | {stat.raw_items_count} | {note} |"
        )

    lines.extend(["", "## Ranked R&D Signal Matrix", ""])

    if not result.items:
        lines.append("_No matching items were emitted for this query/budget configuration._")
    else:
        lines.extend(
            [
                "| # | Tier | Score | Sources | Published | Citations / Stars | Title |",
                "|---:|---|---:|---|---|---|--- |",
            ]
        )
        for idx, item in enumerate(result.items, start=1):
            pub_date = item.published_at[:10] if item.published_at else "N/A"
            metrics = f"{item.citations_count} cit / {item.stars_count} ★"
            sources_str = "+".join(item.sources_merged)
            title_cell = _escape_md_cell(item.title[:95])
            if item.url:
                title_cell = f"[{title_cell}]({item.url})"
            lines.append(
                f"| {idx} | **{item.signal_tier}** | {item.composite_score:.1f} | `{sources_str}` | {pub_date} | {metrics} | {title_cell} |"
            )

        lines.extend(["", "## Detailed Intelligence Cards", ""])
        for idx, item in enumerate(result.items[:15], start=1):
            lines.append(f"### {idx}. [{item.signal_tier}] {item.title}")
            lines.append("")
            lines.append(
                f"- **Composite Score**: `{item.composite_score:.2f}` "
                f"(Relevance `{item.relevance_score:.1f}` · Impact `{item.impact_score:.1f}` · Recency `{item.recency_score:.1f}`)"
            )
            lines.append(
                f"- **Type / Sources**: `{item.item_type}` via `{', '.join(item.sources_merged)}`"
            )
            if item.url:
                lines.append(f"- **Link**: {item.url}")
            if item.published_at:
                lines.append(f"- **Published**: `{item.published_at}`")
            if item.authors_or_owner:
                lines.append(
                    f"- **Authors / Maintainer**: {', '.join(item.authors_or_owner[:6])}"
                )
            identifiers: List[str] = []
            if item.doi:
                identifiers.append(f"DOI `{item.doi}`")
            if item.arxiv_id:
                identifiers.append(f"arXiv `{item.arxiv_id}`")
            if item.repo_full_name:
                identifiers.append(f"Repo `{item.repo_full_name}`")
            if item.release_tag:
                identifiers.append(f"Tag `{item.release_tag}`")
            if identifiers:
                lines.append(f"- **Identifiers**: {' · '.join(identifiers)}")
            if item.tags:
                lines.append(f"- **Tags**: {', '.join(item.tags[:8])}")
            if item.summary:
                lines.append(f"- **Summary**: {item.summary}")
            lines.append("")

    lines.append("---")
    lines.append(
        "*Compliance Notice: All records originate exclusively from official open public APIs (arXiv Atom, GitHub Public REST, OpenAlex Works).*"
    )
    return "\n".join(lines).strip() + "\n"


def run_radar(
    config: RDQueryConfig,
    fetcher: Optional[SafeHttpClient] = None,
    billing: Optional[PPEBillingGuard] = None,
    fixture_data: Optional[Dict[str, Any]] = None,
) -> RadarRunResult:
    """Execute end-to-end multi-source R&D aggregation, dedup, scoring, and PPE accounting."""
    ref_now = (
        parse_iso_datetime(config.reference_now)
        if config.reference_now
        else datetime.now(timezone.utc)
    )
    assert ref_now is not None
    generated_at = format_iso_utc(ref_now)

    client = fetcher or SafeHttpClient(timeout_sec=config.request_timeout_sec)
    guard = billing or PPEBillingGuard(budget_limit_usd=config.max_total_charge_usd)

    raw_items: List[RDItem] = []
    source_stats: List[SourceExecutionStats] = []

    # Charge Actor start event
    start_decision = guard.charge(EVENT_ACTOR_START, 1)
    if start_decision.charged_count == 0 and start_decision.limit_reached:
        for src in config.sources:
            source_stats.append(
                SourceExecutionStats(
                    source=src,
                    status="skipped_budget",
                    error="Budget ceiling below apify-actor-start cost",
                )
            )
        empty_result = RadarRunResult(
            topic=config.topic,
            generated_at=generated_at,
            sources_requested=list(config.sources),
            items=[],
            source_stats=source_stats,
            raw_total_count=0,
            dedup_merged_count=0,
            filtered_out_count=0,
            truncated_by_budget=True,
            billing=guard.summary(),
        )
        if config.include_markdown_digest:
            empty_result.markdown_report = generate_markdown_report(empty_result)
        return empty_result

    # 1. arXiv Official Atom API
    if "arxiv" in config.sources:
        arxiv_url = build_arxiv_query_url(config.topic, config.max_items_per_source)
        query_charge = guard.charge(EVENT_SOURCE_QUERY, 1)
        if query_charge.charged_count == 0:
            source_stats.append(
                SourceExecutionStats(
                    source="arxiv",
                    status="skipped_budget",
                    endpoint=ARXIV_API_ENDPOINT,
                    error="Budget cap reached before arXiv query",
                )
            )
        else:
            try:
                if fixture_data is not None:
                    xml_payload = str(fixture_data.get("arxiv_xml") or "")
                else:
                    xml_payload = client.get_text(
                        arxiv_url, headers={"Accept": "application/atom+xml, application/xml"}
                    ).body_text
                parsed = parse_arxiv_atom(xml_payload, config.topic, fetched_at=generated_at)
                raw_items.extend(parsed)
                source_stats.append(
                    SourceExecutionStats(
                        source="arxiv",
                        status="ok",
                        queries_executed=1,
                        raw_items_count=len(parsed),
                        endpoint=ARXIV_API_ENDPOINT,
                    )
                )
            except (FetchError, SSRFProtectionError, ValueError) as exc:
                source_stats.append(
                    SourceExecutionStats(
                        source="arxiv",
                        status="error",
                        queries_executed=1,
                        endpoint=ARXIV_API_ENDPOINT,
                        error=str(exc),
                    )
                )

    # 2. GitHub Public Search Repositories & Releases API
    if "github" in config.sources:
        gh_search_url = build_github_search_url(
            config.topic,
            days_back=config.days_back,
            max_results=config.max_items_per_source,
            reference_now=ref_now,
        )
        gh_queries = 0
        gh_raw_count = 0
        gh_error: Optional[str] = None
        gh_status = "ok"
        matched_repos: List[RDItem] = []

        search_charge = guard.charge(EVENT_SOURCE_QUERY, 1)
        if search_charge.charged_count == 0:
            gh_status = "skipped_budget"
            gh_error = "Budget cap reached before GitHub search query"
        else:
            gh_queries += 1
            try:
                if fixture_data is not None:
                    gh_payload = fixture_data.get("github_search") or {"items": []}
                else:
                    gh_payload = client.get_text(
                        gh_search_url, headers=get_github_headers()
                    ).body_text
                matched_repos = parse_github_search_repos(
                    gh_payload, config.topic, fetched_at=generated_at
                )
                raw_items.extend(matched_repos)
                gh_raw_count += len(matched_repos)
            except (FetchError, SSRFProtectionError, ValueError) as exc:
                gh_status = "error"
                gh_error = str(exc)

            # Optional Releases enrichment for explicit + top matched repos
            if config.include_github_releases and gh_status != "skipped_budget":
                repo_meta_map: Dict[str, Tuple[int, int]] = {}
                release_targets: List[str] = []
                for repo_name in config.github_repos:
                    if repo_name not in release_targets:
                        release_targets.append(repo_name)
                        repo_meta_map[repo_name] = (0, 0)
                sorted_repos = sorted(
                    matched_repos, key=lambda r: r.stars_count, reverse=True
                )
                for repo_item in sorted_repos:
                    if len(release_targets) >= len(config.github_repos) + config.max_release_repos:
                        break
                    if repo_item.repo_full_name and repo_item.repo_full_name not in release_targets:
                        release_targets.append(repo_item.repo_full_name)
                        repo_meta_map[repo_item.repo_full_name] = (
                            repo_item.stars_count,
                            repo_item.forks_count,
                        )
                    elif repo_item.repo_full_name in repo_meta_map:
                        repo_meta_map[repo_item.repo_full_name] = (
                            repo_item.stars_count,
                            repo_item.forks_count,
                        )

                fixture_releases_map = (
                    fixture_data.get("github_releases")
                    if isinstance(fixture_data, dict)
                    and isinstance(fixture_data.get("github_releases"), dict)
                    else {}
                )

                for target_repo in release_targets:
                    if fixture_data is not None and target_repo not in fixture_releases_map:
                        continue
                    rel_charge = guard.charge(EVENT_SOURCE_QUERY, 1)
                    if rel_charge.charged_count == 0:
                        gh_error = (
                            f"{gh_error}; " if gh_error else ""
                        ) + "Budget cap reached during GitHub release checks"
                        break
                    gh_queries += 1
                    try:
                        if fixture_data is not None:
                            rel_payload = fixture_releases_map.get(target_repo) or []
                        else:
                            rel_url = build_github_releases_url(target_repo, per_page=3)
                            rel_payload = client.get_text(
                                rel_url, headers=get_github_headers()
                            ).body_text
                        stars, forks = repo_meta_map.get(target_repo, (0, 0))
                        rel_items = parse_github_releases(
                            rel_payload,
                            repo_full_name=target_repo,
                            topic=config.topic,
                            fetched_at=generated_at,
                            repo_stars=stars,
                            repo_forks=forks,
                        )
                        raw_items.extend(rel_items)
                        gh_raw_count += len(rel_items)
                    except (FetchError, SSRFProtectionError, ValueError) as exc:
                        gh_error = (
                            f"{gh_error}; " if gh_error else ""
                        ) + f"Release check failed for {target_repo}: {exc}"

        source_stats.append(
            SourceExecutionStats(
                source="github",
                status=gh_status,
                queries_executed=gh_queries,
                raw_items_count=gh_raw_count,
                endpoint=GITHUB_SEARCH_REPOS_ENDPOINT
                if not config.include_github_releases
                else f"{GITHUB_SEARCH_REPOS_ENDPOINT} + {GITHUB_REPO_RELEASES_TEMPLATE}",
                error=gh_error,
            )
        )

    # 3. OpenAlex Public Works API
    if "openalex" in config.sources:
        oa_url = build_openalex_query_url(
            config.topic,
            days_back=config.days_back,
            max_results=config.max_items_per_source,
            mailto=config.openalex_mailto,
            reference_now=ref_now,
        )
        oa_charge = guard.charge(EVENT_SOURCE_QUERY, 1)
        if oa_charge.charged_count == 0:
            source_stats.append(
                SourceExecutionStats(
                    source="openalex",
                    status="skipped_budget",
                    endpoint=OPENALEX_WORKS_ENDPOINT,
                    error="Budget cap reached before OpenAlex query",
                )
            )
        else:
            try:
                if fixture_data is not None:
                    oa_payload = fixture_data.get("openalex_works") or {"results": []}
                else:
                    oa_payload = client.get_text(
                        oa_url, headers={"Accept": "application/json"}
                    ).body_text
                parsed_oa = parse_openalex_works(
                    oa_payload, config.topic, fetched_at=generated_at
                )
                raw_items.extend(parsed_oa)
                source_stats.append(
                    SourceExecutionStats(
                        source="openalex",
                        status="ok",
                        queries_executed=1,
                        raw_items_count=len(parsed_oa),
                        endpoint=OPENALEX_WORKS_ENDPOINT,
                    )
                )
            except (FetchError, SSRFProtectionError, ValueError) as exc:
                source_stats.append(
                    SourceExecutionStats(
                        source="openalex",
                        status="error",
                        queries_executed=1,
                        endpoint=OPENALEX_WORKS_ENDPOINT,
                        error=str(exc),
                    )
                )

    raw_total = len(raw_items)
    deduped, merged_count = deduplicate_items(raw_items)

    # Post-dedup threshold filtering (so merged arXiv+OpenAlex items keep OpenAlex citations)
    filtered_out = 0
    if config.min_citations_or_stars > 0:
        kept: List[RDItem] = []
        for item in deduped:
            if max(item.citations_count, item.stars_count) >= config.min_citations_or_stars:
                kept.append(item)
            else:
                filtered_out += 1
        deduped = kept

    # Deterministic scoring and ranking
    scored = [
        score_item(item, config.topic, config.days_back, ref_now) for item in deduped
    ]
    scored.sort(
        key=lambda x: (
            -x.composite_score,
            -x.impact_score,
            -(parse_iso_datetime(x.published_at).timestamp() if parse_iso_datetime(x.published_at) else 0.0),
            x.title.lower(),
        )
    )

    candidate_items = scored[: config.max_output_items]

    # Budget-aware item emission charging
    item_charge = guard.charge(EVENT_ITEM_ENRICHED, len(candidate_items))
    emitted_items = candidate_items[: item_charge.charged_count]
    truncated_by_budget = bool(
        guard.budget_exhausted
        and (
            len(emitted_items) < len(candidate_items)
            or any(stat.status == "skipped_budget" for stat in source_stats)
        )
    )

    result = RadarRunResult(
        topic=config.topic,
        generated_at=generated_at,
        sources_requested=list(config.sources),
        items=emitted_items,
        source_stats=source_stats,
        raw_total_count=raw_total,
        dedup_merged_count=merged_count,
        filtered_out_count=filtered_out,
        truncated_by_budget=truncated_by_budget,
        billing=guard.summary(),
    )

    if config.include_markdown_digest:
        result.markdown_report = generate_markdown_report(result)

    return result
