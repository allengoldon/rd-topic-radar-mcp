"""Standardized data models for Global R&D Topic Radar."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

VALID_SOURCES: Tuple[str, ...] = ("arxiv", "github", "openalex")
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def utc_now_iso() -> str:
    """Return current UTC time in compact ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse common ISO-8601 timestamps or YYYY-MM-DD strings into UTC datetimes."""
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        raw = raw + "T00:00:00+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_iso_utc(dt: Optional[datetime]) -> str:
    """Format a datetime into canonical ISO-8601 UTC string."""
    if dt is None:
        return ""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _coerce_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "y", "on"):
            return True
        if lowered in ("false", "0", "no", "n", "off"):
            return False
    return bool(value)


def _coerce_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    if value is None or value == "":
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Expected integer, got {value!r}") from exc
    return max(minimum, min(maximum, parsed))


def _coerce_optional_float(
    value: Any, minimum: float, maximum: float
) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Expected numeric value, got {value!r}") from exc
    if parsed < minimum or parsed > maximum:
        raise ValueError(
            f"Numeric value {parsed} out of allowed bounds [{minimum}, {maximum}]"
        )
    return round(parsed, 6)


def _normalize_sources(raw_sources: Any) -> Tuple[str, ...]:
    if raw_sources is None:
        return VALID_SOURCES
    if isinstance(raw_sources, str):
        items = [part.strip().lower() for part in raw_sources.split(",") if part.strip()]
    elif isinstance(raw_sources, Sequence):
        items = [str(part).strip().lower() for part in raw_sources if str(part).strip()]
    else:
        raise ValueError("sources must be a list or comma-separated string")
    deduped: List[str] = []
    for item in items:
        if item not in VALID_SOURCES:
            raise ValueError(
                f"Unsupported source {item!r}; allowed sources: {', '.join(VALID_SOURCES)}"
            )
        if item not in deduped:
            deduped.append(item)
    if not deduped:
        raise ValueError("At least one valid source must be selected")
    return tuple(deduped)


def _normalize_github_repos(raw_repos: Any) -> Tuple[str, ...]:
    if not raw_repos:
        return ()
    if isinstance(raw_repos, str):
        candidates = [part.strip() for part in raw_repos.split(",") if part.strip()]
    elif isinstance(raw_repos, Sequence):
        candidates = [str(part).strip() for part in raw_repos if str(part).strip()]
    else:
        raise ValueError("githubRepos must be a list of 'owner/repo' strings")
    cleaned: List[str] = []
    for repo in candidates:
        trimmed = repo.strip("/")
        if not GITHUB_REPO_RE.match(trimmed):
            raise ValueError(
                f"Invalid GitHub repository specifier {repo!r}; expected 'owner/repo'"
            )
        if trimmed not in cleaned:
            cleaned.append(trimmed)
    return tuple(cleaned)


@dataclass
class RDQueryConfig:
    """Validated query configuration for an R&D Topic Radar run."""

    topic: str
    sources: Tuple[str, ...] = VALID_SOURCES
    days_back: int = 90
    max_items_per_source: int = 10
    max_output_items: int = 25
    include_github_releases: bool = True
    max_release_repos: int = 3
    github_repos: Tuple[str, ...] = ()
    min_citations_or_stars: int = 0
    openalex_mailto: str = ""
    max_total_charge_usd: Optional[float] = None
    request_timeout_sec: int = 20
    include_markdown_digest: bool = True
    reference_now: Optional[str] = None

    def __post_init__(self) -> None:
        self.topic = " ".join(self.topic.split()).strip()
        if not self.topic:
            raise ValueError("topic must be a non-empty string")
        if len(self.topic) > 300:
            raise ValueError("topic length must not exceed 300 characters")
        self.sources = _normalize_sources(self.sources)
        self.days_back = _coerce_int(self.days_back, 90, 1, 3650)
        self.max_items_per_source = _coerce_int(self.max_items_per_source, 10, 1, 50)
        self.max_output_items = _coerce_int(self.max_output_items, 25, 1, 100)
        self.max_release_repos = _coerce_int(self.max_release_repos, 3, 0, 10)
        self.github_repos = _normalize_github_repos(self.github_repos)
        self.min_citations_or_stars = _coerce_int(
            self.min_citations_or_stars, 0, 0, 100000
        )
        self.request_timeout_sec = _coerce_int(self.request_timeout_sec, 20, 3, 60)
        self.openalex_mailto = (self.openalex_mailto or "").strip()
        if self.openalex_mailto and "@" not in self.openalex_mailto:
            raise ValueError("openalexMailto must be a valid email address if provided")
        if self.max_total_charge_usd is not None:
            self.max_total_charge_usd = _coerce_optional_float(
                self.max_total_charge_usd, 0.001, 500.0
            )
        if self.reference_now is not None and parse_iso_datetime(self.reference_now) is None:
            raise ValueError(f"Invalid reference_now ISO timestamp: {self.reference_now!r}")

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> RDQueryConfig:
        """Create a validated RDQueryConfig from camelCase or snake_case input."""
        if not isinstance(payload, dict):
            raise ValueError("Input payload must be a JSON object")

        def pick(*keys: str, default: Any = None) -> Any:
            for key in keys:
                if key in payload and payload[key] is not None:
                    return payload[key]
            return default

        topic = str(pick("topic", default="")).strip()
        return cls(
            topic=topic,
            sources=_normalize_sources(pick("sources", default=VALID_SOURCES)),
            days_back=_coerce_int(pick("daysBack", "days_back", default=90), 90, 1, 3650),
            max_items_per_source=_coerce_int(
                pick("maxItemsPerSource", "max_items_per_source", default=10), 10, 1, 50
            ),
            max_output_items=_coerce_int(
                pick("maxOutputItems", "max_output_items", default=25), 25, 1, 100
            ),
            include_github_releases=_coerce_bool(
                pick("includeGithubReleases", "include_github_releases", default=True),
                True,
            ),
            max_release_repos=_coerce_int(
                pick("maxReleaseRepos", "max_release_repos", default=3), 3, 0, 10
            ),
            github_repos=_normalize_github_repos(
                pick("githubRepos", "github_repos", default=())
            ),
            min_citations_or_stars=_coerce_int(
                pick("minCitationsOrStars", "min_citations_or_stars", default=0),
                0,
                0,
                100000,
            ),
            openalex_mailto=str(
                pick("openalexMailto", "openalex_mailto", default="")
            ).strip(),
            max_total_charge_usd=_coerce_optional_float(
                pick("maxTotalChargeUsd", "max_total_charge_usd", default=None),
                0.001,
                500.0,
            ),
            request_timeout_sec=_coerce_int(
                pick("requestTimeoutSec", "request_timeout_sec", default=20), 20, 3, 60
            ),
            include_markdown_digest=_coerce_bool(
                pick("includeMarkdownDigest", "include_markdown_digest", default=True),
                True,
            ),
            reference_now=pick("referenceNow", "reference_now", default=None),
        )


@dataclass
class RDItem:
    """Normalized cross-source R&D intelligence record."""

    item_id: str
    topic: str
    source: str
    item_type: str
    title: str
    url: str
    published_at: str = ""
    updated_at: str = ""
    authors_or_owner: List[str] = field(default_factory=list)
    summary: str = ""
    tags: List[str] = field(default_factory=list)
    doi: str = ""
    arxiv_id: str = ""
    repo_full_name: str = ""
    release_tag: str = ""
    citations_count: int = 0
    stars_count: int = 0
    forks_count: int = 0
    is_open_access: bool = True
    sources_merged: List[str] = field(default_factory=list)
    recency_score: float = 0.0
    impact_score: float = 0.0
    relevance_score: float = 0.0
    composite_score: float = 0.0
    signal_tier: str = "EMERGING"
    fetched_at: str = ""

    def __post_init__(self) -> None:
        if not self.sources_merged:
            self.sources_merged = [self.source]
        if not self.fetched_at:
            self.fetched_at = utc_now_iso()

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to Apify dataset schema camelCase format."""
        return {
            "itemId": self.item_id,
            "topic": self.topic,
            "source": self.source,
            "sourcesMerged": list(self.sources_merged),
            "itemType": self.item_type,
            "title": self.title,
            "url": self.url,
            "publishedAt": self.published_at,
            "updatedAt": self.updated_at,
            "authorsOrOwner": list(self.authors_or_owner),
            "summary": self.summary,
            "tags": list(self.tags),
            "doi": self.doi,
            "arxivId": self.arxiv_id,
            "repoFullName": self.repo_full_name,
            "releaseTag": self.release_tag,
            "citationsCount": int(self.citations_count),
            "starsCount": int(self.stars_count),
            "forksCount": int(self.forks_count),
            "isOpenAccess": bool(self.is_open_access),
            "recencyScore": round(float(self.recency_score), 2),
            "impactScore": round(float(self.impact_score), 2),
            "relevanceScore": round(float(self.relevance_score), 2),
            "compositeScore": round(float(self.composite_score), 2),
            "signalTier": self.signal_tier,
            "fetchedAt": self.fetched_at,
        }


@dataclass
class SourceExecutionStats:
    """Telemetry for one official source execution."""

    source: str
    status: str
    queries_executed: int = 0
    raw_items_count: int = 0
    endpoint: str = ""
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "status": self.status,
            "queriesExecuted": int(self.queries_executed),
            "rawItemsCount": int(self.raw_items_count),
            "endpoint": self.endpoint,
            "error": self.error,
        }


@dataclass
class BillingSummary:
    """Pay-Per-Event accounting summary for an Actor or MCP run."""

    pricing_model: str = "PAY_PER_EVENT"
    budget_limit_usd: Optional[float] = None
    budget_exhausted: bool = False
    total_charged_usd: float = 0.0
    event_counts: Dict[str, int] = field(default_factory=dict)
    event_costs_usd: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pricingModel": self.pricing_model,
            "budgetLimitUsd": self.budget_limit_usd,
            "budgetExhausted": bool(self.budget_exhausted),
            "totalChargedUsd": round(float(self.total_charged_usd), 6),
            "eventCounts": dict(self.event_counts),
            "eventCostsUsd": {
                k: round(float(v), 6) for k, v in self.event_costs_usd.items()
            },
        }


@dataclass
class RadarRunResult:
    """Complete output of a Global R&D Topic Radar execution."""

    topic: str
    generated_at: str
    sources_requested: List[str]
    items: List[RDItem]
    source_stats: List[SourceExecutionStats]
    raw_total_count: int
    dedup_merged_count: int
    filtered_out_count: int
    truncated_by_budget: bool
    billing: BillingSummary
    markdown_report: str = ""

    def tier_counts(self) -> Dict[str, int]:
        counts = {"BREAKTHROUGH": 0, "HIGH": 0, "MEDIUM": 0, "EMERGING": 0}
        for item in self.items:
            counts[item.signal_tier] = counts.get(item.signal_tier, 0) + 1
        return counts

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "topic": self.topic,
            "generatedAt": self.generated_at,
            "sourcesRequested": list(self.sources_requested),
            "rawTotalCount": int(self.raw_total_count),
            "dedupMergedCount": int(self.dedup_merged_count),
            "filteredOutCount": int(self.filtered_out_count),
            "emittedItemsCount": len(self.items),
            "truncatedByBudget": bool(self.truncated_by_budget),
            "signalTierBreakdown": self.tier_counts(),
            "sourceStats": [stat.to_dict() for stat in self.source_stats],
            "billing": self.billing.to_dict(),
        }

    def to_full_dict(self) -> Dict[str, Any]:
        data = self.to_summary_dict()
        data["items"] = [item.to_dict() for item in self.items]
        if self.markdown_report:
            data["markdownReport"] = self.markdown_report
        return data
