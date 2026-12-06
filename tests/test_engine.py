"""Unit tests for cross-source deduplication, deterministic scoring, and Markdown digest."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.engine import (
    deduplicate_items,
    normalize_title,
    normalize_url,
    run_radar,
    score_item,
)
from src.main import load_fixture_bundle
from src.models import RDItem, RDQueryConfig

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestRadarEngine(unittest.TestCase):
    def test_cross_source_dedup_merges_arxiv_and_openalex_citations(self) -> None:
        bundle = load_fixture_bundle(FIXTURES_DIR / "cli_offline_bundle.json")
        config = RDQueryConfig.from_dict(
            {
                "topic": "agentic rag evaluation",
                "sources": ["arxiv", "github", "openalex"],
                "daysBack": 90,
                "maxOutputItems": 25,
                "referenceNow": "2026-12-01T00:00:00Z",
            }
        )
        result = run_radar(config=config, fixture_data=bundle)

        # Raw items: 2 arxiv + 2 github repos + 1 github release + 2 openalex = 7
        # Duplicate: arXiv 2611.04210 & OpenAlex W4401234567 share DOI + arXiv ID -> 6 unique
        self.assertEqual(result.raw_total_count, 7)
        self.assertEqual(result.dedup_merged_count, 1)
        self.assertEqual(len(result.items), 6)

        merged_matches = [item for item in result.items if item.arxiv_id == "2611.04210"]
        self.assertEqual(len(merged_matches), 1)
        merged = merged_matches[0]
        self.assertEqual(merged.sources_merged, ["arxiv", "openalex"])
        self.assertEqual(merged.citations_count, 148)
        self.assertIn("multi-hop scientific corpora", merged.summary)
        self.assertEqual(merged.signal_tier, "BREAKTHROUGH")

    def test_url_and_title_normalization_dedup(self) -> None:
        item_a = RDItem(
            item_id="a",
            topic="quantum error correction",
            source="openalex",
            item_type="paper",
            title="Fault-Tolerant Quantum Error Correction with LDPC Codes!",
            url="http://www.example.org/papers/ldpc/?utm_source=twitter&ref=abc",
            citations_count=10,
        )
        item_b = RDItem(
            item_id="b",
            topic="quantum error correction",
            source="arxiv",
            item_type="preprint",
            title="fault tolerant quantum error correction with ldpc codes",
            url="https://example.org/papers/ldpc",
            citations_count=0,
        )
        self.assertEqual(normalize_url(item_a.url), normalize_url(item_b.url))
        self.assertEqual(normalize_title(item_a.title), normalize_title(item_b.title))

        deduped, merged_count = deduplicate_items([item_a, item_b])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(merged_count, 1)
        self.assertEqual(deduped[0].sources_merged, ["openalex", "arxiv"])
        self.assertEqual(deduped[0].citations_count, 10)

    def test_deterministic_scoring_ordering_and_reproducibility(self) -> None:
        ref_now = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
        high_signal = RDItem(
            item_id="high",
            topic="agentic rag evaluation",
            source="arxiv",
            sources_merged=["arxiv", "openalex"],
            item_type="preprint",
            title="Agentic RAG Evaluation Benchmark",
            url="https://arxiv.org/abs/2611.00001",
            published_at="2026-11-28T00:00:00Z",
            summary="Comprehensive agentic rag evaluation framework.",
            citations_count=220,
        )
        low_signal = RDItem(
            item_id="low",
            topic="agentic rag evaluation",
            source="openalex",
            sources_merged=["openalex"],
            item_type="paper",
            title="Legacy Information Indexing Survey",
            url="https://example.org/old-survey",
            published_at="2026-01-10T00:00:00Z",
            summary="Historical overview of file indexing.",
            citations_count=1,
        )

        s1 = score_item(high_signal, "agentic rag evaluation", 90, ref_now)
        s2 = score_item(low_signal, "agentic rag evaluation", 90, ref_now)
        self.assertGreater(s1.composite_score, s2.composite_score)
        self.assertEqual(s1.signal_tier, "BREAKTHROUGH")
        self.assertIn(s2.signal_tier, ("EMERGING", "MEDIUM"))

        # Re-scoring yields byte-for-byte identical numbers
        snapshot = (s1.recency_score, s1.impact_score, s1.relevance_score, s1.composite_score)
        s1_again = score_item(high_signal, "agentic rag evaluation", 90, ref_now)
        self.assertEqual(
            snapshot,
            (
                s1_again.recency_score,
                s1_again.impact_score,
                s1_again.relevance_score,
                s1_again.composite_score,
            ),
        )

    def test_post_dedup_min_citations_or_stars_filter(self) -> None:
        bundle = load_fixture_bundle(FIXTURES_DIR / "cli_offline_bundle.json")
        config = RDQueryConfig.from_dict(
            {
                "topic": "agentic rag evaluation",
                "minCitationsOrStars": 100,
                "referenceNow": "2026-12-01T00:00:00Z",
            }
        )
        result = run_radar(config=config, fixture_data=bundle)
        # Unmerged 0-citation arXiv preprint (2611.09871) is filtered out;
        # Merged arXiv+OpenAlex (148 citations) is retained!
        self.assertEqual(result.filtered_out_count, 1)
        self.assertTrue(
            all(max(i.citations_count, i.stars_count) >= 100 for i in result.items)
        )
        self.assertTrue(any(i.arxiv_id == "2611.04210" for i in result.items))

    def test_markdown_digest_structure(self) -> None:
        bundle = load_fixture_bundle(FIXTURES_DIR / "cli_offline_bundle.json")
        config = RDQueryConfig.from_dict(
            {
                "topic": "agentic rag evaluation",
                "includeMarkdownDigest": True,
                "referenceNow": "2026-12-01T00:00:00Z",
            }
        )
        result = run_radar(config=config, fixture_data=bundle)
        md = result.markdown_report
        self.assertIn("# Global R&D Topic Radar — agentic rag evaluation", md)
        self.assertIn("## Executive Overview", md)
        self.assertIn("## Source Execution Telemetry", md)
        self.assertIn("## Ranked R&D Signal Matrix", md)
        self.assertIn("## Detailed Intelligence Cards", md)
        self.assertIn("arxiv+openalex", md)
        self.assertIn("Compliance Notice", md)


if __name__ == "__main__":
    unittest.main()
