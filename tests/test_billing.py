"""Unit tests for Apify Pay-Per-Event (PPE) billing ledger and budget cap soft-stop."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.billing import (
    EVENT_ACTOR_START,
    EVENT_ITEM_ENRICHED,
    EVENT_SOURCE_QUERY,
    PPEBillingGuard,
    estimate_ppe_cost,
    resolve_effective_budget_limit_usd,
)
from src.engine import run_radar
from src.main import load_fixture_bundle
from src.models import RDQueryConfig

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@dataclass
class _MockApifyChargeResult:
    charged_count: int
    event_charge_limit_reached: bool = False


class TestPPEBillingGuard(unittest.TestCase):
    def test_standard_unbounded_charging_precision(self) -> None:
        guard = PPEBillingGuard()
        d1 = guard.charge(EVENT_ACTOR_START, 1)
        d2 = guard.charge(EVENT_SOURCE_QUERY, 3)
        d3 = guard.charge(EVENT_ITEM_ENRICHED, 10)

        self.assertEqual(d1.charged_count, 1)
        self.assertEqual(d2.charged_count, 3)
        self.assertEqual(d3.charged_count, 10)
        self.assertFalse(guard.budget_exhausted)
        # 0.005 + 3*0.008 + 10*0.002 = 0.049 exact
        self.assertEqual(guard.total_charged_usd, 0.049)

    def test_soft_stop_caps_item_emission_without_exceeding_budget(self) -> None:
        # Budget $0.017 -> start ($0.005) + 1 query ($0.008) = $0.013 -> remaining $0.004 -> max 2 items
        guard = PPEBillingGuard(budget_limit_usd=0.017)
        self.assertEqual(guard.charge(EVENT_ACTOR_START, 1).charged_count, 1)
        self.assertEqual(guard.charge(EVENT_SOURCE_QUERY, 1).charged_count, 1)

        # Second query ($0.008) exceeds remaining $0.004 -> soft stop (0 charged)
        second_q = guard.charge(EVENT_SOURCE_QUERY, 1)
        self.assertEqual(second_q.charged_count, 0)
        self.assertTrue(second_q.limit_reached)
        self.assertTrue(guard.budget_exhausted)

        # Emitting 10 items gets capped at 2 items ($0.004)
        item_res = guard.charge(EVENT_ITEM_ENRICHED, 10)
        self.assertEqual(item_res.charged_count, 2)
        self.assertTrue(item_res.limit_reached)
        self.assertLessEqual(guard.total_charged_usd, 0.017)
        self.assertEqual(guard.total_charged_usd, 0.017)

    def test_budget_below_actor_start_aborts_cleanly(self) -> None:
        bundle = load_fixture_bundle(FIXTURES_DIR / "cli_offline_bundle.json")
        config = RDQueryConfig.from_dict(
            {
                "topic": "agentic rag evaluation",
                "maxTotalChargeUsd": 0.003,
                "referenceNow": "2026-12-01T00:00:00Z",
            }
        )
        result = run_radar(config=config, fixture_data=bundle)
        self.assertTrue(result.billing.budget_exhausted)
        self.assertTrue(result.truncated_by_budget)
        self.assertEqual(result.billing.total_charged_usd, 0.0)
        self.assertEqual(len(result.items), 0)
        self.assertTrue(all(s.status == "skipped_budget" for s in result.source_stats))

    def test_engine_soft_stop_preserves_partial_sources_and_items(self) -> None:
        # Budget $0.025:
        # start ($0.005) + arxiv ($0.008) + github search ($0.008) = $0.021
        # remaining $0.004 -> skips github release & openalex ($0.008 each), emits 2 items ($0.004)
        bundle = load_fixture_bundle(FIXTURES_DIR / "cli_offline_bundle.json")
        config = RDQueryConfig.from_dict(
            {
                "topic": "agentic rag evaluation",
                "sources": ["arxiv", "github", "openalex"],
                "maxTotalChargeUsd": 0.025,
                "referenceNow": "2026-12-01T00:00:00Z",
            }
        )
        result = run_radar(config=config, fixture_data=bundle)
        self.assertTrue(result.billing.budget_exhausted)
        self.assertTrue(result.truncated_by_budget)
        self.assertLessEqual(result.billing.total_charged_usd, 0.025)
        self.assertEqual(len(result.items), 2)
        stat_by_source = {s.source: s for s in result.source_stats}
        self.assertEqual(stat_by_source["arxiv"].status, "ok")
        self.assertEqual(stat_by_source["github"].status, "ok")
        self.assertEqual(stat_by_source["openalex"].status, "skipped_budget")

    def test_apify_callback_limit_signal_respected(self) -> None:
        def fake_apify_charge(event_name: str, count: int) -> _MockApifyChargeResult:
            if event_name == EVENT_ITEM_ENRICHED:
                return _MockApifyChargeResult(charged_count=3, event_charge_limit_reached=True)
            return _MockApifyChargeResult(charged_count=count, event_charge_limit_reached=False)

        guard = PPEBillingGuard(charge_callback=fake_apify_charge)
        guard.charge(EVENT_ACTOR_START, 1)
        res = guard.charge(EVENT_ITEM_ENRICHED, 10)
        self.assertEqual(res.charged_count, 3)
        self.assertTrue(res.limit_reached)
        self.assertTrue(guard.budget_exhausted)

    def test_estimate_ppe_cost_scenarios(self) -> None:
        est = estimate_ppe_cost(
            sources=["arxiv", "github", "openalex"],
            max_items_per_source=10,
            max_output_items=20,
            include_github_releases=True,
            max_total_charge_usd=0.05,
        )
        self.assertEqual(est["pricingModel"], "PAY_PER_EVENT")
        self.assertLessEqual(
            est["estimatesUsd"]["minimumRunUsd"], est["estimatesUsd"]["typicalRunUsd"]
        )
        self.assertLessEqual(
            est["estimatesUsd"]["typicalRunUsd"], est["estimatesUsd"]["maximumCeilingUsd"]
        )
        self.assertEqual(est["budgetAssessment"], "soft_stop_may_cap_items_or_releases")

    def test_non_finite_budget_limit_treated_as_unbounded(self) -> None:
        self.assertIsNone(resolve_effective_budget_limit_usd(None, float("inf")))
        self.assertIsNone(resolve_effective_budget_limit_usd(float("nan"), float("inf")))
        self.assertEqual(resolve_effective_budget_limit_usd(0.25, float("inf")), 0.25)

        for non_finite in (float("inf"), float("-inf"), float("nan")):
            guard = PPEBillingGuard(budget_limit_usd=non_finite)
            self.assertIsNone(guard.budget_limit_usd)
            self.assertIsNone(guard.remaining_budget_usd())
            decision = guard.charge(EVENT_ACTOR_START, 1)
            self.assertEqual(decision.charged_count, 1)
            self.assertFalse(decision.limit_reached)


if __name__ == "__main__":
    unittest.main()
