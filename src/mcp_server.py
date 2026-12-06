"""Standard JSON-RPC 2.0 stdio Model Context Protocol (MCP) server for Global R&D Topic Radar."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, IO, List, Optional, Tuple

from . import __version__
from .billing import PPEBillingGuard, estimate_ppe_cost, read_env_budget_limit_usd, resolve_effective_budget_limit_usd
from .engine import run_radar
from .fetcher import SafeHttpClient
from .models import RDQueryConfig, VALID_SOURCES
from .sources import get_source_coverage_catalog

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "rd-topic-radar-mcp"


TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "search_rd_topic",
        "description": (
            "Search and rank global R&D signals across arXiv Atom API, GitHub Public "
            "Repositories & Releases API, and OpenAlex Scholarly Works API. Returns "
            "cross-source deduplicated items, deterministic recency/impact scores, "
            "PPE billing telemetry, and an optional Markdown briefing."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "Primary research or engineering topic to monitor.",
                },
                "sources": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(VALID_SOURCES)},
                    "default": list(VALID_SOURCES),
                    "description": "Subset of official sources to query.",
                },
                "daysBack": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 3650,
                    "default": 90,
                    "description": "Lookback window in days.",
                },
                "maxItemsPerSource": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                    "description": "Maximum raw items fetched per official API.",
                },
                "maxOutputItems": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 25,
                    "description": "Maximum deduplicated items emitted.",
                },
                "includeGithubReleases": {
                    "type": "boolean",
                    "default": True,
                    "description": "Also inspect latest releases of top matched GitHub repositories.",
                },
                "githubRepos": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Explicit 'owner/repo' repositories to check for recent releases.",
                },
                "minCitationsOrStars": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 100000,
                    "default": 0,
                    "description": "Optional minimum citation or GitHub star threshold.",
                },
                "maxTotalChargeUsd": {
                    "type": "number",
                    "minimum": 0.01,
                    "maximum": 50.0,
                    "description": "Optional Pay-Per-Event USD spending ceiling.",
                },
                "includeMarkdownDigest": {
                    "type": "boolean",
                    "default": True,
                    "description": "Include a formatted Markdown executive brief in the response.",
                },
            },
            "required": ["topic"],
        },
    },
    {
        "name": "get_source_coverage",
        "description": (
            "Inspect official public API endpoints, extracted R&D signals, compliance guarantees, "
            "and cross-source deduplication rules supported by Global R&D Topic Radar."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "enum": ["all", "arxiv", "github", "openalex"],
                    "default": "all",
                    "description": "Filter coverage metadata to a specific official source or 'all'.",
                }
            },
        },
    },
    {
        "name": "estimate_ppe_cost",
        "description": (
            "Calculate transparent pre-run Apify Pay-Per-Event (PPE) cost estimates "
            "(minimum, typical, and maximum ceiling USD) for a planned R&D Topic Radar query."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sources": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(VALID_SOURCES)},
                    "default": list(VALID_SOURCES),
                },
                "maxItemsPerSource": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                },
                "maxOutputItems": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 25,
                },
                "includeGithubReleases": {
                    "type": "boolean",
                    "default": True,
                },
                "githubRepos": {
                    "type": "array",
                    "items": {"type": "string"},
                    "default": [],
                },
                "maxTotalChargeUsd": {
                    "type": "number",
                    "minimum": 0.01,
                    "maximum": 50.0,
                },
            },
        },
    },
]


def _jsonrpc_result(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(
    req_id: Any, code: int, message: str, data: Optional[Any] = None
) -> Dict[str, Any]:
    err: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class RDMcpServer:
    """Stateless JSON-RPC 2.0 MCP Server exposing Global R&D Topic Radar tools."""

    def __init__(
        self,
        fetcher: Optional[SafeHttpClient] = None,
        fixture_data: Optional[Dict[str, Any]] = None,
        reference_now: Optional[str] = None,
    ) -> None:
        self._fetcher = fetcher
        self._fixture_data = fixture_data
        self._reference_now = reference_now

    def _call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if name == "get_source_coverage":
            source_filter = str(arguments.get("source") or "all")
            payload = get_source_coverage_catalog(source_filter)
            return {
                "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                "isError": False,
            }

        if name == "estimate_ppe_cost":
            raw_sources = arguments.get("sources") or list(VALID_SOURCES)
            sources = [str(s).strip().lower() for s in raw_sources if str(s).strip()]
            for src in sources:
                if src not in VALID_SOURCES:
                    raise ValueError(f"Unsupported source {src!r}")
            payload = estimate_ppe_cost(
                sources=sources,
                max_items_per_source=int(arguments.get("maxItemsPerSource", 10)),
                max_output_items=int(arguments.get("maxOutputItems", 25)),
                include_github_releases=bool(arguments.get("includeGithubReleases", True)),
                github_repos=list(arguments.get("githubRepos") or []),
                max_total_charge_usd=(
                    float(arguments["maxTotalChargeUsd"])
                    if arguments.get("maxTotalChargeUsd") is not None
                    else None
                ),
            )
            return {
                "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                "isError": False,
            }

        if name == "search_rd_topic":
            merged_args = dict(arguments)
            if self._reference_now and "referenceNow" not in merged_args and "reference_now" not in merged_args:
                merged_args["referenceNow"] = self._reference_now
            config = RDQueryConfig.from_dict(merged_args)
            effective_budget = resolve_effective_budget_limit_usd(
                config.max_total_charge_usd, read_env_budget_limit_usd()
            )
            guard = PPEBillingGuard(budget_limit_usd=effective_budget)
            result = run_radar(
                config=config,
                fetcher=self._fetcher,
                billing=guard,
                fixture_data=self._fixture_data,
            )
            return {
                "content": [
                    {"type": "text", "text": json.dumps(result.to_full_dict(), indent=2)}
                ],
                "isError": False,
            }

        raise KeyError(f"Unknown MCP tool: {name}")

    def handle_request(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process a single decoded JSON-RPC 2.0 request or notification."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON-RPC 2.0 object")

        method = message.get("method")
        req_id = message.get("id")
        is_notification = "id" not in message

        if not isinstance(method, str) or not method:
            if is_notification:
                return None
            return _jsonrpc_error(req_id, -32600, "Invalid Request: missing method")

        params = message.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, dict):
            if is_notification:
                return None
            return _jsonrpc_error(req_id, -32602, "Invalid params: expected object")

        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": __version__},
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            tool_name = params.get("name")
            tool_args = params.get("arguments") or {}
            if not isinstance(tool_name, str) or not tool_name:
                return _jsonrpc_error(req_id, -32602, "Invalid params: missing tool name")
            if not isinstance(tool_args, dict):
                return _jsonrpc_error(req_id, -32602, "Invalid params: tool arguments must be object")
            try:
                tool_result = self._call_tool(tool_name, tool_args)
                return _jsonrpc_result(req_id, tool_result)
            except KeyError as exc:
                return _jsonrpc_error(req_id, -32602, str(exc))
            except Exception as exc:
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                        "isError": True,
                    },
                )

        if is_notification:
            return None
        return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")

    def _read_message(self, stream: IO[str]) -> Tuple[Optional[str], Optional[str]]:
        """Read either a newline-delimited JSON line or Content-Length framed payload."""
        while True:
            line = stream.readline()
            if not line:
                return None, None
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.lower().startswith("content-length:"):
                content_length = int(stripped.split(":", 1)[1].strip())
                # Consume remaining headers until empty line
                while True:
                    hdr = stream.readline()
                    if not hdr or hdr.strip() == "":
                        break
                body = stream.read(content_length)
                return body, "framed"
            return stripped, "jsonl"

    def _write_message(
        self, stream: IO[str], payload: Dict[str, Any], mode: str
    ) -> None:
        encoded = json.dumps(
            payload, separators=(",", ":"), ensure_ascii=(mode == "framed")
        )
        if mode == "framed":
            byte_len = len(encoded.encode("utf-8"))
            stream.write(f"Content-Length: {byte_len}\r\n\r\n{encoded}")
        else:
            stream.write(encoded + "\n")
        stream.flush()

    def serve_stdio(
        self,
        in_stream: Optional[IO[str]] = None,
        out_stream: Optional[IO[str]] = None,
    ) -> None:
        """Serve JSON-RPC 2.0 MCP requests over stdio until EOF."""
        reader = in_stream or sys.stdin
        writer = out_stream or sys.stdout
        while True:
            raw, mode = self._read_message(reader)
            if raw is None or mode is None:
                break
            try:
                decoded = json.loads(raw)
            except json.JSONDecodeError as exc:
                self._write_message(
                    writer,
                    _jsonrpc_error(None, -32700, f"Parse error: {exc}"),
                    mode,
                )
                continue
            response = self.handle_request(decoded)
            if response is not None:
                self._write_message(writer, response, mode)


def main() -> int:
    server = RDMcpServer()
    server.serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
