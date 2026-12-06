"""Apify Pay-Per-Event (PPE) billing ledger, cost estimator, and budget soft-stop guard."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from typing import Any, Callable, Dict, Optional, Sequence

from .models import BillingSummary, VALID_SOURCES

EVENT_ACTOR_START = "apify-actor-start"
EVENT_SOURCE_QUERY = "rd-source-query"
EVENT_ITEM_ENRICHED = "rd-item-enriched"

DEFAULT_EVENT_PRICES_USD: Dict[str, float] = {
    EVENT_ACTOR_START: 0.005,
    EVENT_SOURCE_QUERY: 0.008,
    EVENT_ITEM_ENRICHED: 0.002,
}

MICRO_USD_SCALE = 1_000_000


def _usd_to_micros(amount: float) -> int:
    return int(round(float(amount) * MICRO_USD_SCALE))


def _micros_to_usd(micros: int) -> float:
    return round(micros / MICRO_USD_SCALE, 6)


def _is_finite_positive(value: Optional[float]) -> bool:
    if value is None:
        return False
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(numeric) and numeric > 0


def _is_finite_non_negative(value: Optional[float]) -> bool:
    if value is None:
        return False
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(numeric) and numeric >= 0


def read_env_budget_limit_usd() -> Optional[float]:
    """Read Apify platform budget ceiling env var if configured."""
    raw = os.environ.get("ACTOR_MAX_TOTAL_CHARGE_USD", "").strip()
    if not raw:
        return None
    try:
        parsed = float(raw)
    except ValueError:
        return None
    if not _is_finite_positive(parsed):
        return None
    return round(parsed, 6)


def resolve_effective_budget_limit_usd(
    explicit_limit_usd: Optional[float] = None,
    platform_limit_usd: Optional[float] = None,
) -> Optional[float]:
    """Return the strictest active USD budget cap between explicit and platform limits."""
    candidates = [
        float(val)
        for val in (explicit_limit_usd, platform_limit_usd)
        if _is_finite_positive(val)
    ]
    if not candidates:
        return None
    return round(min(candidates), 6)


@dataclass
class ChargeDecision:
    """Result of attempting to charge a PPE event against the budget guard."""

    event_name: str
    requested_count: int
    charged_count: int
    unit_price_usd: float
    charged_usd: float
    limit_reached: bool
    remaining_budget_usd: Optional[float]


class PPEBillingGuard:
    """Deterministic Pay-Per-Event accounting and soft-stop budget guard."""

    def __init__(
        self,
        budget_limit_usd: Optional[float] = None,
        prices_usd: Optional[Dict[str, float]] = None,
        charge_callback: Optional[Callable[[str, int], Any]] = None,
    ) -> None:
        self.prices_usd: Dict[str, float] = dict(DEFAULT_EVENT_PRICES_USD)
        if prices_usd:
            for key, value in prices_usd.items():
                self.prices_usd[key] = float(value)

        self._budget_limit_micros: Optional[int] = (
            _usd_to_micros(budget_limit_usd)
            if _is_finite_non_negative(budget_limit_usd)
            else None
        )
        self._total_charged_micros: int = 0
        self._event_counts: Dict[str, int] = {
            EVENT_ACTOR_START: 0,
            EVENT_SOURCE_QUERY: 0,
            EVENT_ITEM_ENRICHED: 0,
        }
        self._event_micros: Dict[str, int] = {
            EVENT_ACTOR_START: 0,
            EVENT_SOURCE_QUERY: 0,
            EVENT_ITEM_ENRICHED: 0,
        }
        self._budget_exhausted: bool = False
        self._charge_callback = charge_callback

    @property
    def budget_limit_usd(self) -> Optional[float]:
        if self._budget_limit_micros is None:
            return None
        return _micros_to_usd(self._budget_limit_micros)

    @property
    def budget_exhausted(self) -> bool:
        return self._budget_exhausted

    @property
    def total_charged_usd(self) -> float:
        return _micros_to_usd(self._total_charged_micros)

    def remaining_budget_usd(self) -> Optional[float]:
        if self._budget_limit_micros is None:
            return None
        return _micros_to_usd(max(0, self._budget_limit_micros - self._total_charged_micros))

    def unit_price_usd(self, event_name: str) -> float:
        if event_name not in self.prices_usd:
            raise ValueError(f"Unknown PPE event name: {event_name!r}")
        return self.prices_usd[event_name]

    def max_affordable_count(self, event_name: str, requested_count: int) -> int:
        """Compute how many units of an event fit inside the remaining USD budget."""
        if requested_count <= 0:
            return 0
        unit_micros = _usd_to_micros(self.unit_price_usd(event_name))
        if self._budget_limit_micros is None or unit_micros <= 0:
            return requested_count
        remaining_micros = max(0, self._budget_limit_micros - self._total_charged_micros)
        return min(requested_count, remaining_micros // unit_micros)

    def can_afford(self, event_name: str, count: int = 1) -> bool:
        return self.max_affordable_count(event_name, count) >= count

    def charge(self, event_name: str, count: int = 1) -> ChargeDecision:
        """Charge up to `count` units without exceeding the configured USD budget cap."""
        unit_price = self.unit_price_usd(event_name)
        unit_micros = _usd_to_micros(unit_price)
        if count <= 0:
            return ChargeDecision(
                event_name=event_name,
                requested_count=0,
                charged_count=0,
                unit_price_usd=unit_price,
                charged_usd=0.0,
                limit_reached=self._budget_exhausted,
                remaining_budget_usd=self.remaining_budget_usd(),
            )

        affordable = self.max_affordable_count(event_name, count)
        limit_reached = affordable < count
        if limit_reached:
            self._budget_exhausted = True

        actual_charged = affordable
        if actual_charged > 0 and self._charge_callback is not None:
            callback_result = self._charge_callback(event_name, actual_charged)
            if callback_result is not None:
                if hasattr(callback_result, "charged_count"):
                    actual_charged = max(
                        0, min(actual_charged, int(callback_result.charged_count))
                    )
                if getattr(callback_result, "event_charge_limit_reached", False):
                    limit_reached = True
                    self._budget_exhausted = True

        delta_micros = actual_charged * unit_micros
        self._total_charged_micros += delta_micros
        self._event_counts[event_name] = self._event_counts.get(event_name, 0) + actual_charged
        self._event_micros[event_name] = self._event_micros.get(event_name, 0) + delta_micros

        return ChargeDecision(
            event_name=event_name,
            requested_count=count,
            charged_count=actual_charged,
            unit_price_usd=unit_price,
            charged_usd=_micros_to_usd(delta_micros),
            limit_reached=limit_reached,
            remaining_budget_usd=self.remaining_budget_usd(),
        )

    def summary(self) -> BillingSummary:
        return BillingSummary(
            pricing_model="PAY_PER_EVENT",
            budget_limit_usd=self.budget_limit_usd,
            budget_exhausted=self._budget_exhausted,
            total_charged_usd=self.total_charged_usd,
            event_counts=dict(self._event_counts),
            event_costs_usd={
                key: _micros_to_usd(val) for key, val in self._event_micros.items()
            },
        )


def estimate_ppe_cost(
    sources: Sequence[str] = VALID_SOURCES,
    max_items_per_source: int = 10,
    max_output_items: int = 25,
    include_github_releases: bool = True,
    max_release_repos: int = 3,
    github_repos: Sequence[str] = (),
    max_total_charge_usd: Optional[float] = None,
    prices_usd: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Estimate Pay-Per-Event run costs across minimum, typical, and maximum scenarios."""
    prices = dict(DEFAULT_EVENT_PRICES_USD)
    if prices_usd:
        prices.update(prices_usd)

    normalized_sources = [s.strip().lower() for s in sources if s.strip()]
    base_queries = len(normalized_sources)
    extra_release_queries = 0
    if "github" in normalized_sources and include_github_releases:
        extra_release_queries = max(0, max_release_repos) + len(
            [r for r in github_repos if r.strip()]
        )

    min_queries = base_queries
    typical_queries = base_queries + (min(2, extra_release_queries) if extra_release_queries else 0)
    max_queries = base_queries + extra_release_queries

    raw_capacity = max(1, len(normalized_sources)) * max(1, max_items_per_source)
    if extra_release_queries:
        raw_capacity += extra_release_queries * 3

    max_emitted = min(max(1, max_output_items), raw_capacity)
    typical_emitted = min(max_emitted, max(1, int(round(max_emitted * 0.7))))
    min_emitted = min(max_emitted, max(1, min(5, max_emitted)))

    def calc(queries: int, items: int) -> float:
        micros = (
            _usd_to_micros(prices[EVENT_ACTOR_START])
            + queries * _usd_to_micros(prices[EVENT_SOURCE_QUERY])
            + items * _usd_to_micros(prices[EVENT_ITEM_ENRICHED])
        )
        return _micros_to_usd(micros)

    min_cost = calc(min_queries, min_emitted)
    typical_cost = calc(typical_queries, typical_emitted)
    max_cost = calc(max_queries, max_emitted)

    budget_assessment = "unbounded"
    if _is_finite_non_negative(max_total_charge_usd):
        assert max_total_charge_usd is not None
        if max_total_charge_usd < prices[EVENT_ACTOR_START]:
            budget_assessment = "below_actor_start_minimum"
        elif max_total_charge_usd < min_cost:
            budget_assessment = "tight_partial_run_expected"
        elif max_total_charge_usd < max_cost:
            budget_assessment = "soft_stop_may_cap_items_or_releases"
        else:
            budget_assessment = "sufficient_for_full_run"

    return {
        "pricingModel": "PAY_PER_EVENT",
        "unitPricesUsd": dict(prices),
        "assumptions": {
            "sources": normalized_sources,
            "maxItemsPerSource": int(max_items_per_source),
            "maxOutputItems": int(max_output_items),
            "includeGithubReleases": bool(include_github_releases),
            "maxReleaseRepos": int(max_release_repos),
            "explicitGithubReposCount": len([r for r in github_repos if r.strip()]),
        },
        "estimatesUsd": {
            "minimumRunUsd": min_cost,
            "typicalRunUsd": typical_cost,
            "maximumCeilingUsd": max_cost,
        },
        "eventRanges": {
            "sourceQueries": {"min": min_queries, "typical": typical_queries, "max": max_queries},
            "enrichedItems": {"min": min_emitted, "typical": typical_emitted, "max": max_emitted},
        },
        "budgetCapUsd": max_total_charge_usd,
        "budgetAssessment": budget_assessment,
    }
