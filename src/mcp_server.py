"""JSON-RPC 2.0 stdio Model Context Protocol (MCP) Server for Podcast RSS & iTunes Intel."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, IO, List, Mapping, Optional

from src import __version__
from src.engine import RadarEngine
from src.models import RadarConfig
from src.sources import get_supported_sources_catalog

MCP_PROTOCOL_VERSION: str = "2024-11-05"
PACKAGE_ROOT: Path = Path(__file__).resolve().parent.parent


def _load_pricing_plan() -> Dict[str, Any]:
    plan_path = PACKAGE_ROOT / ".actor" / "pay_per_event_plan.json"
    if plan_path.is_file():
        return json.loads(plan_path.read_text(encoding="utf-8"))
    return {"pricingModel": "PAY_PER_EVENT", "events": []}


TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "search_podcasts_and_rss",
        "description": (
            "Search Apple iTunes Podcast Search API and parse public RSS 2.0 / Atom XML feeds "
            "for update cadence & activity scoring, episode summaries, durations, topic tags, "
            "and Zero-PII public guest mentions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Primary search query (for example: artificial intelligence, venture capital, cybersecurity).",
                    "default": "artificial intelligence",
                },
                "keywords": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional topic keywords matched across show and episode text.",
                },
                "country": {
                    "type": "string",
                    "description": "Two-letter iTunes storefront country code (default: US).",
                    "default": "US",
                },
                "lang": {
                    "type": "string",
                    "description": "Optional ISO language prefix filter (e.g., en, es, de).",
                },
                "explicit_filter": {
                    "type": "string",
                    "enum": ["all", "clean", "explicit"],
                    "default": "all",
                },
                "min_episodes": {
                    "type": "integer",
                    "default": 1,
                },
                "only_active": {
                    "type": "boolean",
                    "default": False,
                },
                "active_within_days": {
                    "type": "integer",
                    "default": 90,
                },
                "max_itunes_results": {
                    "type": "integer",
                    "default": 15,
                },
                "max_feeds_to_fetch": {
                    "type": "integer",
                    "default": 10,
                },
                "max_episodes_per_feed": {
                    "type": "integer",
                    "default": 5,
                },
                "max_output_items": {
                    "type": "integer",
                    "default": 15,
                },
                "max_budget_usd": {
                    "type": "number",
                    "description": "Optional finite PPE budget cap in USD.",
                },
            },
        },
    },
    {
        "name": "inspect_podcast_rss_feeds",
        "description": (
            "Directly parse and score one or more public Podcast RSS 2.0 / Atom XML feed URLs "
            "with SSRF DNS/redirect validation, cadence scoring, episode summaries, and guest mentions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "rss_urls": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of public podcast RSS 2.0 or Atom XML feed URLs.",
                },
                "keywords": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional topic keywords for relevance scoring.",
                },
                "max_episodes_per_feed": {
                    "type": "integer",
                    "default": 5,
                },
                "allow_http_feeds": {
                    "type": "boolean",
                    "default": True,
                },
            },
            "required": ["rss_urls"],
        },
    },
    {
        "name": "get_podcast_intel_brief",
        "description": (
            "Generate a structured PODCAST_INTEL_BRIEF.md Markdown brief summarizing ranked podcasts, "
            "update cadence tiers, topic tags, guest mentions, and recent episode highlights."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": "artificial intelligence"},
                "keywords": {"type": "array", "items": {"type": "string"}},
                "rss_urls": {"type": "array", "items": {"type": "string"}},
                "country": {"type": "string", "default": "US"},
                "only_active": {"type": "boolean", "default": False},
                "max_feeds_to_fetch": {"type": "integer", "default": 8},
                "max_output_items": {"type": "integer", "default": 10},
            },
        },
    },
    {
        "name": "list_intel_sources",
        "description": (
            "List official Apple iTunes & Podcast RSS/Atom sources, Zero-PII/SSRF compliance policy, "
            "and DevPulse Labs Apify Store / MCP Production Starter Kit ecosystem links."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


RESOURCE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "uri": "podcast-intel://sources",
        "name": "Supported Podcast Intelligence Sources",
        "description": "Official Apple iTunes API & RSS/Atom catalog with Zero-PII/SSRF policy.",
        "mimeType": "application/json",
    },
    {
        "uri": "podcast-intel://pricing",
        "name": "Pay-Per-Event Pricing Plan",
        "description": "Apify Pay-Per-Event (PPE) event definitions and USD rates.",
        "mimeType": "application/json",
    },
]


class PodcastIntelMcpServer:
    """Stateless JSON-RPC 2.0 MCP server wrapping RadarEngine."""

    def __init__(self, engine: Optional[RadarEngine] = None) -> None:
        self._engine = engine or RadarEngine()

    def handle_request(self, request: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
        """Process a single JSON-RPC 2.0 request object and return a response dict (or None for notifications)."""
        if not isinstance(request, Mapping):
            return self._error(None, -32600, "Invalid Request: expected JSON object.")

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") if isinstance(request.get("params"), Mapping) else {}

        if not isinstance(method, str) or not method:
            return self._error(req_id, -32600, "Invalid Request: missing method.")

        if method.startswith("notifications/"):
            return None

        if method == "initialize":
            return self._result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {
                        "name": "podcast-rss-intel-mcp",
                        "version": __version__,
                    },
                },
            )

        if method == "ping":
            return self._result(req_id, {})

        if method == "tools/list":
            return self._result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        if method == "resources/list":
            return self._result(req_id, {"resources": RESOURCE_DEFINITIONS})

        if method == "resources/read":
            return self._handle_resource_read(req_id, params)

        return self._error(req_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(
        self, req_id: Any, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        tool_name = str(params.get("name") or "").strip()
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, Mapping):
            return self._error(req_id, -32602, "Tool arguments must be a JSON object.")

        if tool_name == "list_intel_sources":
            payload = get_supported_sources_catalog()
            return self._result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, indent=2, ensure_ascii=True),
                        }
                    ],
                    "structuredContent": payload,
                    "isError": False,
                },
            )

        if tool_name == "search_podcasts_and_rss":
            config = RadarConfig.from_input(arguments)
            result = self._engine.run(config)
            summary = result.to_summary_dict()
            return self._result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(summary, indent=2, ensure_ascii=True),
                        }
                    ],
                    "structuredContent": summary,
                    "isError": False,
                },
            )

        if tool_name == "inspect_podcast_rss_feeds":
            merged_args = dict(arguments)
            merged_args.setdefault("query", "")
            rss_urls = merged_args.get("rss_urls") or merged_args.get("rssUrls") or []
            if not rss_urls:
                return self._error(req_id, -32602, "inspect_podcast_rss_feeds requires non-empty rss_urls.")
            merged_args.setdefault("max_feeds_to_fetch", max(1, len(rss_urls)))
            merged_args.setdefault("max_output_items", max(1, len(rss_urls)))
            config = RadarConfig.from_input(merged_args)
            result = self._engine.run(config)
            summary = result.to_summary_dict()
            return self._result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(summary, indent=2, ensure_ascii=True),
                        }
                    ],
                    "structuredContent": summary,
                    "isError": False,
                },
            )

        if tool_name == "get_podcast_intel_brief":
            config = RadarConfig.from_input(arguments)
            result = self._engine.run(config)
            return self._result(
                req_id,
                {
                    "content": [{"type": "text", "text": result.markdown_brief}],
                    "structuredContent": {
                        "run_timestamp": result.run_timestamp,
                        "total_returned": result.total_returned,
                        "billing": result.billing,
                        "markdown_brief": result.markdown_brief,
                    },
                    "isError": False,
                },
            )

        return self._error(req_id, -32602, f"Unknown tool: {tool_name}")

    def _handle_resource_read(
        self, req_id: Any, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        uri = str(params.get("uri") or "").strip()
        if uri == "podcast-intel://sources":
            text = json.dumps(get_supported_sources_catalog(), indent=2, ensure_ascii=True)
            return self._result(
                req_id,
                {
                    "contents": [
                        {"uri": uri, "mimeType": "application/json", "text": text}
                    ]
                },
            )
        if uri == "podcast-intel://pricing":
            text = json.dumps(_load_pricing_plan(), indent=2, ensure_ascii=True)
            return self._result(
                req_id,
                {
                    "contents": [
                        {"uri": uri, "mimeType": "application/json", "text": text}
                    ]
                },
            )
        return self._error(req_id, -32602, f"Unknown resource URI: {uri}")

    def serve_stdio(
        self,
        stdin: Optional[IO[str]] = None,
        stdout: Optional[IO[str]] = None,
    ) -> None:
        """Serve newline-delimited JSON-RPC 2.0 MCP traffic over stdio."""
        in_stream = stdin or sys.stdin
        out_stream = stdout or sys.stdout

        for raw_line in in_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                resp = self._error(None, -32700, f"Parse error: {exc}")
                out_stream.write(json.dumps(resp, ensure_ascii=True) + "\n")
                out_stream.flush()
                continue

            response = self.handle_request(request)
            if response is not None:
                out_stream.write(json.dumps(response, ensure_ascii=True) + "\n")
                out_stream.flush()

    @staticmethod
    def _result(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }


def run_mcp_stdio(engine: Optional[RadarEngine] = None) -> int:
    server = PodcastIntelMcpServer(engine=engine)
    server.serve_stdio()
    return 0
