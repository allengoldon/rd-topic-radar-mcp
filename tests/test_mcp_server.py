"""Unit tests for standard JSON-RPC 2.0 stdio MCP server."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.main import load_fixture_bundle
from src.mcp_server import MCP_PROTOCOL_VERSION, RDMcpServer, SERVER_NAME

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestRDMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = load_fixture_bundle(FIXTURES_DIR / "cli_offline_bundle.json")
        self.server = RDMcpServer(
            fixture_data=self.bundle,
            reference_now="2026-12-01T00:00:00Z",
        )

    def test_initialize_and_notification_and_ping(self) -> None:
        init_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": MCP_PROTOCOL_VERSION},
            }
        )
        assert init_resp is not None
        self.assertEqual(init_resp["id"], 1)
        self.assertEqual(init_resp["result"]["protocolVersion"], MCP_PROTOCOL_VERSION)
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], SERVER_NAME)
        self.assertIn("tools", init_resp["result"]["capabilities"])

        notif_resp = self.server.handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.assertIsNone(notif_resp)

        ping_resp = self.server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        assert ping_resp is not None
        self.assertEqual(ping_resp["result"], {})

    def test_tools_list_exposes_three_required_tools(self) -> None:
        resp = self.server.handle_request({"jsonrpc": "2.0", "id": 10, "method": "tools/list"})
        assert resp is not None
        tools = resp["result"]["tools"]
        names = [tool["name"] for tool in tools]
        self.assertEqual(
            names,
            ["search_rd_topic", "get_source_coverage", "estimate_ppe_cost"],
        )
        for tool in tools:
            self.assertIn("description", tool)
            self.assertIn("inputSchema", tool)

    def test_tools_call_all_three_tools(self) -> None:
        # 1. get_source_coverage
        cov_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 20,
                "method": "tools/call",
                "params": {"name": "get_source_coverage", "arguments": {"source": "all"}},
            }
        )
        assert cov_resp is not None
        self.assertFalse(cov_resp["result"]["isError"])
        cov_payload = json.loads(cov_resp["result"]["content"][0]["text"])
        self.assertEqual(set(cov_payload["sources"].keys()), {"arxiv", "github", "openalex"})

        # 2. estimate_ppe_cost
        cost_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {
                    "name": "estimate_ppe_cost",
                    "arguments": {
                        "sources": ["arxiv", "github", "openalex"],
                        "maxOutputItems": 20,
                        "maxTotalChargeUsd": 0.25,
                    },
                },
            }
        )
        assert cost_resp is not None
        self.assertFalse(cost_resp["result"]["isError"])
        cost_payload = json.loads(cost_resp["result"]["content"][0]["text"])
        self.assertEqual(cost_payload["pricingModel"], "PAY_PER_EVENT")
        self.assertEqual(cost_payload["budgetAssessment"], "sufficient_for_full_run")

        # 3. search_rd_topic (offline via injected fixture_data)
        search_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {
                    "name": "search_rd_topic",
                    "arguments": {
                        "topic": "agentic rag evaluation",
                        "sources": ["arxiv", "github", "openalex"],
                        "maxOutputItems": 10,
                    },
                },
            }
        )
        assert search_resp is not None
        self.assertFalse(search_resp["result"]["isError"])
        search_payload = json.loads(search_resp["result"]["content"][0]["text"])
        self.assertEqual(search_payload["emittedItemsCount"], 6)
        self.assertEqual(search_payload["dedupMergedCount"], 1)
        self.assertIn("markdownReport", search_payload)
        self.assertGreater(search_payload["billing"]["totalChargedUsd"], 0.0)

    def test_error_handling_unknown_method_and_tool(self) -> None:
        bad_method = self.server.handle_request(
            {"jsonrpc": "2.0", "id": 30, "method": "resources/nonexistent"}
        )
        assert bad_method is not None
        self.assertEqual(bad_method["error"]["code"], -32601)

        bad_tool = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 31,
                "method": "tools/call",
                "params": {"name": "no_such_tool", "arguments": {}},
            }
        )
        assert bad_tool is not None
        self.assertEqual(bad_tool["error"]["code"], -32602)

        bad_args = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 32,
                "method": "tools/call",
                "params": {"name": "search_rd_topic", "arguments": {"topic": "   "}},
            }
        )
        assert bad_args is not None
        self.assertTrue(bad_args["result"]["isError"])

    def test_serve_stdio_jsonl_and_content_length_framing(self) -> None:
        # Newline-delimited JSON-RPC stdio
        in_lines = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                "{broken-json",
            ]
        ) + "\n"
        out_buf = io.StringIO()
        self.server.serve_stdio(io.StringIO(in_lines), out_buf)
        responses = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(responses), 3)
        self.assertEqual(responses[0]["id"], 1)
        self.assertEqual(responses[1]["id"], 2)
        self.assertEqual(responses[2]["error"]["code"], -32700)

        # Content-Length framed stdio
        req_body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "search_rd_topic",
                    "arguments": {"topic": "agentic rag evaluation"},
                },
            }
        )
        framed_in = f"Content-Length: {len(req_body.encode('utf-8'))}\r\n\r\n{req_body}"
        framed_out = io.StringIO()
        self.server.serve_stdio(io.StringIO(framed_in), framed_out)
        raw_out = framed_out.getvalue()
        self.assertTrue(raw_out.startswith("Content-Length: "))
        header_part, body_part = raw_out.split("\r\n\r\n", 1)
        declared_len = int(header_part.split(":", 1)[1].strip())
        self.assertEqual(declared_len, len(body_part.encode("utf-8")))
        decoded = json.loads(body_part)
        self.assertEqual(decoded["id"], 99)
        self.assertFalse(decoded["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
