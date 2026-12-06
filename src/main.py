"""Apify Actor and local CLI entrypoint for Global R&D Topic Radar."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence

from .billing import (
    EVENT_ACTOR_START,
    EVENT_ITEM_ENRICHED,
    EVENT_SOURCE_QUERY,
    PPEBillingGuard,
    estimate_ppe_cost,
    read_env_budget_limit_usd,
    resolve_effective_budget_limit_usd,
)
from .engine import run_radar
from .mcp_server import RDMcpServer
from .models import RDQueryConfig, RadarRunResult, VALID_SOURCES


def load_fixture_bundle(fixture_path: Path) -> Dict[str, Any]:
    """Load an offline JSON fixture bundle, resolving optional relative file references."""
    raw_text = fixture_path.read_text(encoding="utf-8")
    bundle = json.loads(raw_text)
    if not isinstance(bundle, dict):
        raise ValueError("Fixture bundle must be a JSON object")

    base_dir = fixture_path.resolve().parent
    resolved: Dict[str, Any] = dict(bundle)

    if "arxiv_xml_file" in bundle and "arxiv_xml" not in resolved:
        xml_file = (base_dir / str(bundle["arxiv_xml_file"])).resolve()
        resolved["arxiv_xml"] = xml_file.read_text(encoding="utf-8")

    if "github_search_file" in bundle and "github_search" not in resolved:
        gh_file = (base_dir / str(bundle["github_search_file"])).resolve()
        resolved["github_search"] = json.loads(gh_file.read_text(encoding="utf-8"))

    if "openalex_works_file" in bundle and "openalex_works" not in resolved:
        oa_file = (base_dir / str(bundle["openalex_works_file"])).resolve()
        resolved["openalex_works"] = json.loads(oa_file.read_text(encoding="utf-8"))

    if "github_releases_files" in bundle and isinstance(bundle["github_releases_files"], dict):
        rel_map: Dict[str, Any] = dict(resolved.get("github_releases") or {})
        for repo_name, rel_file_name in bundle["github_releases_files"].items():
            rel_path = (base_dir / str(rel_file_name)).resolve()
            rel_map[str(repo_name)] = json.loads(rel_path.read_text(encoding="utf-8"))
        resolved["github_releases"] = rel_map

    return resolved


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rd-topic-radar-mcp",
        description="Global R&D Topic Radar (arXiv + GitHub + OpenAlex + MCP)",
    )
    parser.add_argument("--topic", type=str, help="R&D topic query string")
    parser.add_argument(
        "--sources",
        type=str,
        default=",".join(VALID_SOURCES),
        help="Comma-separated official sources (arxiv,github,openalex)",
    )
    parser.add_argument("--days-back", type=int, default=90, help="Lookback window in days")
    parser.add_argument(
        "--max-items-per-source",
        type=int,
        default=10,
        help="Maximum raw items fetched per source",
    )
    parser.add_argument(
        "--max-output-items",
        type=int,
        default=25,
        help="Maximum deduplicated items emitted",
    )
    parser.add_argument(
        "--no-github-releases",
        action="store_true",
        help="Disable GitHub release enrichment queries",
    )
    parser.add_argument(
        "--github-repos",
        type=str,
        default="",
        help="Comma-separated explicit GitHub owner/repo targets for release tracking",
    )
    parser.add_argument(
        "--min-citations-or-stars",
        type=int,
        default=0,
        help="Minimum citation or star threshold",
    )
    parser.add_argument(
        "--openalex-mailto",
        type=str,
        default="",
        help="Optional contact email for OpenAlex polite pool",
    )
    parser.add_argument(
        "--max-total-charge-usd",
        type=float,
        default=None,
        help="Optional PPE USD budget ceiling",
    )
    parser.add_argument(
        "--fixture",
        type=str,
        default=None,
        help="Path to offline JSON fixture bundle (disables live network calls)",
    )
    parser.add_argument(
        "--input-file",
        type=str,
        default=None,
        help="Path to Apify-compatible JSON input file",
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Optional path to write full JSON output",
    )
    parser.add_argument(
        "--output-md",
        type=str,
        default=None,
        help="Optional path to write Markdown executive brief",
    )
    parser.add_argument(
        "--reference-now",
        type=str,
        default=None,
        help="Optional ISO-8601 UTC timestamp for deterministic scoring",
    )
    parser.add_argument(
        "--estimate-cost",
        action="store_true",
        help="Print pre-run PPE cost estimate JSON and exit",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run JSON-RPC 2.0 stdio MCP server instead of single CLI execution",
    )
    return parser


def _write_cli_outputs(
    result: RadarRunResult,
    output_json: Optional[str],
    output_md: Optional[str],
) -> None:
    full_payload = result.to_full_dict()
    if output_json:
        out_path = Path(output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(full_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    if output_md and result.markdown_report:
        md_path = Path(output_md)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(result.markdown_report, encoding="utf-8")

    if not output_json:
        print(json.dumps(full_payload, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(result.to_summary_dict(), indent=2, ensure_ascii=False))


def run_cli(argv: Optional[Sequence[str]] = None) -> int:
    """Execute local CLI or MCP mode without requiring the Apify SDK."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    fixture_data: Optional[Dict[str, Any]] = None
    if args.fixture:
        fixture_data = load_fixture_bundle(Path(args.fixture))

    if args.mcp:
        server = RDMcpServer(
            fixture_data=fixture_data,
            reference_now=args.reference_now,
        )
        server.serve_stdio()
        return 0

    if args.estimate_cost:
        sources = [s.strip().lower() for s in args.sources.split(",") if s.strip()]
        repos = [r.strip() for r in args.github_repos.split(",") if r.strip()]
        estimate = estimate_ppe_cost(
            sources=sources,
            max_items_per_source=args.max_items_per_source,
            max_output_items=args.max_output_items,
            include_github_releases=not args.no_github_releases,
            github_repos=repos,
            max_total_charge_usd=args.max_total_charge_usd,
        )
        print(json.dumps(estimate, indent=2))
        return 0

    if args.input_file:
        payload = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
        if args.topic:
            payload["topic"] = args.topic
        if args.reference_now:
            payload["referenceNow"] = args.reference_now
        if args.max_total_charge_usd is not None:
            payload["maxTotalChargeUsd"] = args.max_total_charge_usd
        config = RDQueryConfig.from_dict(payload)
    else:
        if not args.topic:
            parser.error("--topic or --input-file is required in local CLI mode")
        config = RDQueryConfig.from_dict(
            {
                "topic": args.topic,
                "sources": [s.strip() for s in args.sources.split(",") if s.strip()],
                "daysBack": args.days_back,
                "maxItemsPerSource": args.max_items_per_source,
                "maxOutputItems": args.max_output_items,
                "includeGithubReleases": not args.no_github_releases,
                "githubRepos": [r.strip() for r in args.github_repos.split(",") if r.strip()],
                "minCitationsOrStars": args.min_citations_or_stars,
                "openalexMailto": args.openalex_mailto,
                "maxTotalChargeUsd": args.max_total_charge_usd,
                "includeMarkdownDigest": True,
                "referenceNow": args.reference_now,
            }
        )

    effective_budget = resolve_effective_budget_limit_usd(
        config.max_total_charge_usd, read_env_budget_limit_usd()
    )
    guard = PPEBillingGuard(budget_limit_usd=effective_budget)
    result = run_radar(config=config, billing=guard, fixture_data=fixture_data)
    _write_cli_outputs(result, args.output_json, args.output_md)
    return 0


async def run_apify_actor() -> None:
    """Run inside the Apify platform runtime with Dataset, KV Store, and PPE charging."""
    from apify import Actor  # type: ignore

    async with Actor:
        raw_input = await Actor.get_input() or {}
        config = RDQueryConfig.from_dict(raw_input)

        platform_limit: Optional[float] = None
        charging_manager = getattr(Actor, "get_charging_manager", None)
        if callable(charging_manager):
            try:
                cm = charging_manager()
                get_max = getattr(cm, "get_max_total_charge_usd", None)
                if callable(get_max):
                    val = get_max()
                    if val is not None:
                        platform_limit = float(val)
            except Exception:
                platform_limit = None

        effective_budget = resolve_effective_budget_limit_usd(
            config.max_total_charge_usd,
            resolve_effective_budget_limit_usd(platform_limit, read_env_budget_limit_usd()),
        )
        guard = PPEBillingGuard(budget_limit_usd=effective_budget)
        result = run_radar(config=config, billing=guard)

        # Synchronize Pay-Per-Event charges with Apify platform charging manager
        charge_fn = getattr(Actor, "charge", None)
        if callable(charge_fn):
            for event_name in (EVENT_ACTOR_START, EVENT_SOURCE_QUERY, EVENT_ITEM_ENRICHED):
                count = int(result.billing.event_counts.get(event_name, 0))
                if count > 0:
                    try:
                        await charge_fn(event_name=event_name, count=count)
                    except Exception as exc:
                        Actor.log.warning(
                            "PPE charge notification for %s (count=%s) skipped: %s",
                            event_name,
                            count,
                            exc,
                        )

        dataset_items: List[Dict[str, Any]] = [item.to_dict() for item in result.items]
        if dataset_items:
            await Actor.push_data(dataset_items)

        await Actor.set_value("SUMMARY", result.to_summary_dict())
        if config.include_markdown_digest and result.markdown_report:
            await Actor.set_value(
                "REPORT.md",
                result.markdown_report,
                content_type="text/markdown; charset=utf-8",
            )


def main(argv: Optional[Sequence[str]] = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    is_apify_env = os.environ.get("APIFY_IS_AT_HOME", "").strip().lower() in ("1", "true")

    if args_list or not is_apify_env:
        if not args_list:
            # Allow seamless Apify local storage run when apify SDK is installed and no CLI args given
            try:
                import apify  # noqa: F401
            except ImportError:
                return run_cli(["--help"])
            asyncio.run(run_apify_actor())
            return 0
        return run_cli(args_list)

    asyncio.run(run_apify_actor())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
