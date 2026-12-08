"""Unit tests for JSON-RPC 2.0 MCP server, CLI runner, glama.json, and Apify schemas."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.engine import RadarEngine
from src.main import run_cli
from src.mcp_server import PodcastIntelMcpServer
from tests.test_sources_and_engine import SAMPLE_RSS2_XML, _StubFetcher

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


class TestMcpCliAndSchemas(unittest.TestCase):
    def _build_engine(self) -> RadarEngine:
        now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
        fetcher = _StubFetcher(
            itunes_payload={
                "results": [
                    {
                        "collectionId": 1001,
                        "collectionName": "Founders & Frontier AI",
                        "artistName": "Frontier Media Group",
                        "feedUrl": "https://feeds.example.org/frontier.xml",
                        "primaryGenreName": "Technology",
                        "trackCount": 3,
                        "releaseDate": "2026-12-07T14:00:00Z",
                    }
                ]
            },
            feeds={"https://feeds.example.org/frontier.xml": SAMPLE_RSS2_XML},
        )
        return RadarEngine(fetcher=fetcher, now_provider=lambda: now)

    def test_mcp_protocol_flow(self) -> None:
        server = PodcastIntelMcpServer(engine=self._build_engine())

        init_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "podcast-rss-intel-mcp")

        self.assertIsNone(
            server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"})
        )

        tools_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
        self.assertEqual(
            tool_names,
            [
                "search_podcasts_and_rss",
                "inspect_podcast_rss_feeds",
                "get_podcast_intel_brief",
                "list_intel_sources",
            ],
        )

        call_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "search_podcasts_and_rss",
                    "arguments": {"query": "AI"},
                },
            }
        )
        self.assertFalse(call_resp["result"]["isError"])
        self.assertEqual(call_resp["result"]["structuredContent"]["total_returned"], 1)

        brief_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "get_podcast_intel_brief",
                    "arguments": {"query": "AI"},
                },
            }
        )
        self.assertIn("MCP Production Starter Kit ($29/$49)", brief_resp["result"]["content"][0]["text"])

        res_resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "resources/read",
                "params": {"uri": "podcast-intel://pricing"},
            }
        )
        pricing = json.loads(res_resp["result"]["contents"][0]["text"])
        self.assertEqual(pricing["pricingModel"], "PAY_PER_EVENT")

        # Stdio streaming check
        stdin = io.StringIO(
            json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}) + "\n{bad json\n"
        )
        stdout = io.StringIO()
        server.serve_stdio(stdin=stdin, stdout=stdout)
        lines = stdout.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["result"], {})
        self.assertEqual(json.loads(lines[1])["error"]["code"], -32700)

    def test_cli_outputs_json_and_markdown(self) -> None:
        engine = self._build_engine()
        with tempfile.TemporaryDirectory() as tmpdir:
            json_path = Path(tmpdir) / "report.json"
            md_path = Path(tmpdir) / "PODCAST_INTEL_BRIEF.md"
            buf = io.StringIO()
            old_stdout = __import__("sys").stdout
            try:
                __import__("sys").stdout = buf
                rc = run_cli(
                    [
                        "--query",
                        "AI",
                        "--format",
                        "markdown",
                        "--output-json",
                        str(json_path),
                        "--output-md",
                        str(md_path),
                    ],
                    engine=engine,
                )
            finally:
                __import__("sys").stdout = old_stdout
            self.assertEqual(rc, 0)
            self.assertTrue(json_path.is_file())
            self.assertTrue(md_path.is_file())
            data = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(data["total_returned"], 1)
            self.assertIn("Podcast RSS & Apple iTunes Intelligence Brief", buf.getvalue())

    def test_schemas_and_glama_json(self) -> None:
        glama = json.loads((PACKAGE_ROOT / "glama.json").read_text(encoding="utf-8"))
        self.assertEqual(glama["maintainers"], ["allengoldon"])

        actor = json.loads((PACKAGE_ROOT / ".actor" / "actor.json").read_text(encoding="utf-8"))
        self.assertEqual(actor["name"], "podcast-rss-intel-mcp")

        input_schema = json.loads(
            (PACKAGE_ROOT / ".actor" / "input_schema.json").read_text(encoding="utf-8")
        )
        for prop_name, prop_def in input_schema["properties"].items():
            if prop_def.get("isSecret"):
                self.assertNotIn(
                    "default",
                    prop_def,
                    f"isSecret field {prop_name} must not define a default",
                )

        ppe = json.loads(
            (PACKAGE_ROOT / ".actor" / "pay_per_event_plan.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ppe["pricingModel"], "PAY_PER_EVENT")
        self.assertEqual(len(ppe["events"]), 4)


if __name__ == "__main__":
    unittest.main()
