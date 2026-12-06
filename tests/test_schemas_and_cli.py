"""Unit tests validating .actor/*.json schemas and end-to-end offline CLI execution."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.billing import (
    DEFAULT_EVENT_PRICES_USD,
    EVENT_ACTOR_START,
    EVENT_ITEM_ENRICHED,
    EVENT_SOURCE_QUERY,
)
from src.models import RDItem

ACTOR_DIR = PROJECT_ROOT / ".actor"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestActorSchemasAndCli(unittest.TestCase):
    def test_all_actor_schemas_valid_and_complete(self) -> None:
        expected_files = (
            "actor.json",
            "input_schema.json",
            "dataset_schema.json",
            "output_schema.json",
            "pay_per_event_plan.json",
        )
        parsed = {}
        for filename in expected_files:
            file_path = ACTOR_DIR / filename
            self.assertTrue(file_path.is_file(), f"Missing .actor/{filename}")
            parsed[filename] = json.loads(file_path.read_text(encoding="utf-8"))

        # actor.json consistency
        actor = parsed["actor.json"]
        self.assertEqual(actor["actorSpecification"], 1)
        self.assertEqual(actor["name"], "rd-topic-radar-mcp")
        self.assertTrue((ACTOR_DIR / actor["dockerfile"]).resolve().is_file())
        self.assertTrue((ACTOR_DIR / actor["readme"]).resolve().is_file())
        self.assertTrue((ACTOR_DIR / actor["input"]).resolve().is_file())
        self.assertTrue((ACTOR_DIR / actor["output"]).resolve().is_file())
        self.assertTrue((ACTOR_DIR / actor["storages"]["dataset"]).resolve().is_file())

        # input_schema.json consistency
        input_schema = parsed["input_schema.json"]
        self.assertEqual(input_schema["schemaVersion"], 1)
        self.assertIn("topic", input_schema["properties"])
        self.assertIn("topic", input_schema["required"])
        self.assertIn("sources", input_schema["properties"])
        self.assertIn("maxTotalChargeUsd", input_schema["properties"])

        # dataset_schema.json covers every RDItem.to_dict() key
        dataset_schema = parsed["dataset_schema.json"]
        schema_props = set(dataset_schema["fields"]["properties"].keys())
        sample_item_keys = set(
            RDItem(
                item_id="id1",
                topic="rag",
                source="arxiv",
                item_type="preprint",
                title="Sample",
                url="https://arxiv.org/abs/2611.00001",
            )
            .to_dict()
            .keys()
        )
        self.assertTrue(
            sample_item_keys.issubset(schema_props),
            f"Missing dataset_schema fields: {sample_item_keys - schema_props}",
        )
        self.assertIn("overview", dataset_schema["views"])

        # output_schema.json consistency
        output_schema = parsed["output_schema.json"]
        self.assertEqual(output_schema["actorOutputSchemaVersion"], 1)
        for key in ("summary", "markdownReport", "items"):
            self.assertIn(key, output_schema["properties"])

        # pay_per_event_plan.json matches billing.py constants & unit prices
        ppe = parsed["pay_per_event_plan.json"]
        self.assertEqual(ppe["pricingModel"], "PAY_PER_EVENT")
        events = ppe["events"]
        for event_name in (EVENT_ACTOR_START, EVENT_SOURCE_QUERY, EVENT_ITEM_ENRICHED):
            self.assertIn(event_name, events)
            self.assertEqual(
                float(events[event_name]["recommendedPriceUsd"]),
                DEFAULT_EVENT_PRICES_USD[event_name],
            )

    def test_cli_end_to_end_offline_execution(self) -> None:
        fixture_path = FIXTURES_DIR / "cli_offline_bundle.json"
        with tempfile.TemporaryDirectory() as tmpdir:
            out_json = Path(tmpdir) / "radar_out.json"
            out_md = Path(tmpdir) / "radar_report.md"

            cmd = [
                sys.executable,
                "-B",
                "-m",
                "src.main",
                "--topic",
                "agentic rag evaluation",
                "--fixture",
                str(fixture_path),
                "--reference-now",
                "2026-12-01T00:00:00Z",
                "--output-json",
                str(out_json),
                "--output-md",
                str(out_md),
            ]
            proc = subprocess.run(
                cmd,
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"CLI failed: {proc.stderr}")
            self.assertTrue(out_json.is_file())
            self.assertTrue(out_md.is_file())

            stdout_summary = json.loads(proc.stdout)
            self.assertEqual(stdout_summary["topic"], "agentic rag evaluation")
            self.assertEqual(stdout_summary["emittedItemsCount"], 6)
            self.assertEqual(stdout_summary["dedupMergedCount"], 1)

            full_json = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(len(full_json["items"]), 6)
            self.assertEqual(full_json["billing"]["pricingModel"], "PAY_PER_EVENT")
            # 1 start ($0.005) + 4 queries (arxiv + gh search + 1 gh release + openalex = $0.032) + 6 items ($0.012) = $0.049
            self.assertEqual(full_json["billing"]["totalChargedUsd"], 0.049)

            md_text = out_md.read_text(encoding="utf-8")
            self.assertIn("# Global R&D Topic Radar — agentic rag evaluation", md_text)
            self.assertIn("open-eval-labs/agentic-rag-eval", md_text)

    def test_cli_estimate_cost_mode(self) -> None:
        cmd = [
            sys.executable,
            "-B",
            "-m",
            "src.main",
            "--estimate-cost",
            "--sources",
            "arxiv,github,openalex",
            "--max-output-items",
            "20",
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["pricingModel"], "PAY_PER_EVENT")
        self.assertIn("estimatesUsd", payload)

    def test_cli_mcp_stdio_end_to_end(self) -> None:
        fixture_path = FIXTURES_DIR / "cli_offline_bundle.json"
        cmd = [
            sys.executable,
            "-B",
            "-m",
            "src.main",
            "--mcp",
            "--fixture",
            str(fixture_path),
            "--reference-now",
            "2026-12-01T00:00:00Z",
        ]
        stdin_payload = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": "search_rd_topic",
                            "arguments": {"topic": "agentic rag evaluation"},
                        },
                    }
                ),
            ]
        ) + "\n"
        proc = subprocess.run(
            cmd,
            input=stdin_payload,
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "rd-topic-radar-mcp")
        self.assertEqual(len(lines[1]["result"]["tools"]), 3)
        call_data = json.loads(lines[2]["result"]["content"][0]["text"])
        self.assertEqual(call_data["emittedItemsCount"], 6)
        self.assertEqual(call_data["dedupMergedCount"], 1)


if __name__ == "__main__":
    unittest.main()
