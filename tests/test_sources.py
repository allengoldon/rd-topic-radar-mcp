"""Unit tests for arXiv, GitHub, and OpenAlex official API parsers and query builders."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.sources import (
    build_arxiv_query_url,
    build_github_releases_url,
    build_github_search_url,
    build_openalex_query_url,
    get_source_coverage_catalog,
    normalize_arxiv_id,
    normalize_doi,
    parse_arxiv_atom,
    parse_github_releases,
    parse_github_search_repos,
    parse_openalex_works,
    reconstruct_openalex_abstract,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestSourcesParsers(unittest.TestCase):
    def test_parse_arxiv_atom_fixture(self) -> None:
        xml_text = (FIXTURES_DIR / "arxiv_sample.xml").read_text(encoding="utf-8")
        items = parse_arxiv_atom(
            xml_text, topic="agentic rag evaluation", fetched_at="2026-12-01T00:00:00Z"
        )
        self.assertEqual(len(items), 2)

        first = items[0]
        self.assertEqual(first.source, "arxiv")
        self.assertEqual(first.item_type, "preprint")
        self.assertEqual(first.arxiv_id, "2611.04210")
        self.assertEqual(first.doi, "10.48550/arxiv.2611.04210")
        self.assertTrue(first.url.startswith("https://arxiv.org/abs/"))
        self.assertEqual(first.authors_or_owner, ["Elena Rostova", "Marcus Chen"])
        self.assertIn("cs.CL", first.tags)
        self.assertIn("cs.AI", first.tags)
        self.assertEqual(first.published_at, "2026-11-24T09:15:00Z")
        self.assertNotIn("\n", first.title)

    def test_parse_arxiv_rejects_doctype_entity(self) -> None:
        xxe_xml = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY x "y">]><feed/>'
        with self.assertRaises(ValueError):
            parse_arxiv_atom(xxe_xml, topic="security")

    def test_parse_github_search_repos_fixture(self) -> None:
        raw_json = (FIXTURES_DIR / "github_search_sample.json").read_text(encoding="utf-8")
        items = parse_github_search_repos(
            raw_json, topic="agentic rag evaluation", fetched_at="2026-12-01T00:00:00Z"
        )
        self.assertEqual(len(items), 2)

        top_repo = items[0]
        self.assertEqual(top_repo.source, "github_repo")
        self.assertEqual(top_repo.item_type, "repository")
        self.assertEqual(top_repo.repo_full_name, "open-eval-labs/agentic-rag-eval")
        self.assertEqual(top_repo.stars_count, 3420)
        self.assertEqual(top_repo.forks_count, 410)
        self.assertIn("Python", top_repo.tags)
        self.assertIn("Apache-2.0", top_repo.tags)
        self.assertEqual(top_repo.authors_or_owner, ["open-eval-labs"])

    def test_parse_github_releases_fixture_skips_drafts(self) -> None:
        raw_json = (FIXTURES_DIR / "github_releases_sample.json").read_text(encoding="utf-8")
        items = parse_github_releases(
            raw_json,
            repo_full_name="open-eval-labs/agentic-rag-eval",
            topic="agentic rag evaluation",
            fetched_at="2026-12-01T00:00:00Z",
            repo_stars=3420,
            repo_forks=410,
        )
        # Draft release must be excluded
        self.assertEqual(len(items), 1)
        rel = items[0]
        self.assertEqual(rel.source, "github_release")
        self.assertEqual(rel.item_type, "release")
        self.assertEqual(rel.release_tag, "v2.4.0")
        self.assertEqual(rel.stars_count, 3420)
        self.assertEqual(rel.forks_count, 410)
        self.assertIn("v2.4.0", rel.title)

    def test_parse_openalex_works_fixture(self) -> None:
        raw_json = (FIXTURES_DIR / "openalex_works_sample.json").read_text(encoding="utf-8")
        items = parse_openalex_works(
            raw_json, topic="agentic rag evaluation", fetched_at="2026-12-01T00:00:00Z"
        )
        self.assertEqual(len(items), 2)

        first = items[0]
        self.assertEqual(first.source, "openalex")
        self.assertEqual(first.item_type, "paper")
        self.assertEqual(first.citations_count, 148)
        self.assertEqual(first.doi, "10.48550/arxiv.2611.04210")
        self.assertEqual(first.arxiv_id, "2611.04210")
        self.assertTrue(first.is_open_access)
        self.assertEqual(
            first.summary,
            "Benchmarking agentic RAG evaluation with verifiable citations.",
        )

        second = items[1]
        self.assertEqual(second.citations_count, 215)
        self.assertEqual(second.doi, "10.1145/3612345.3619999")
        self.assertEqual(second.arxiv_id, "")
        self.assertIn("Knowledge Graphs", second.tags)

    def test_query_builders_and_normalizers(self) -> None:
        ref_now = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
        arxiv_url = build_arxiv_query_url("agentic rag evaluation", max_results=15)
        self.assertTrue(arxiv_url.startswith("https://export.arxiv.org/api/query?"))
        self.assertIn("max_results=15", arxiv_url)

        gh_url = build_github_search_url(
            "agentic rag evaluation", days_back=30, max_results=12, reference_now=ref_now
        )
        self.assertTrue(gh_url.startswith("https://api.github.com/search/repositories?"))
        self.assertIn("2026-11-01", gh_url)

        rel_url = build_github_releases_url("open-eval-labs/agentic-rag-eval", per_page=3)
        self.assertEqual(
            rel_url,
            "https://api.github.com/repos/open-eval-labs/agentic-rag-eval/releases?per_page=3",
        )

        oa_url = build_openalex_query_url(
            "agentic rag evaluation",
            days_back=60,
            max_results=10,
            mailto="research@example.org",
            reference_now=ref_now,
        )
        self.assertTrue(oa_url.startswith("https://api.openalex.org/works?"))
        self.assertIn("mailto=research%40example.org", oa_url)

        self.assertEqual(normalize_doi("https://doi.org/10.1145/ABC.123."), "10.1145/abc.123")
        self.assertEqual(normalize_arxiv_id("https://arxiv.org/pdf/2611.04210v3"), "2611.04210")
        self.assertEqual(
            reconstruct_openalex_abstract({"Hello": [0], "world": [1]}), "Hello world"
        )

    def test_source_coverage_catalog(self) -> None:
        all_cov = get_source_coverage_catalog("all")
        self.assertEqual(set(all_cov["sources"].keys()), {"arxiv", "github", "openalex"})

        arxiv_cov = get_source_coverage_catalog("arxiv")
        self.assertEqual(list(arxiv_cov["sources"].keys()), ["arxiv"])

        with self.assertRaises(ValueError):
            get_source_coverage_catalog("unknown_source")


if __name__ == "__main__":
    unittest.main()
