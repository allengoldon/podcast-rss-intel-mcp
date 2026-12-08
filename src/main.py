"""Apify Actor and local CLI entrypoint for Podcast RSS & Apple iTunes Intelligence Radar."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from src.engine import RadarEngine
from src.mcp_server import run_mcp_stdio
from src.models import RadarConfig, SUPPORTED_EXPLICIT_FILTERS


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="podcast-rss-intel-mcp",
        description=(
            "Discover podcasts via Apple iTunes Podcast Search API and parse public "
            "RSS 2.0 / Atom XML feeds for cadence scoring, episodes, topics, and guest mentions."
        ),
    )
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Primary search query for Apple iTunes Podcast Search API.",
    )
    parser.add_argument(
        "--keywords",
        type=str,
        default=None,
        help="Comma-separated topic keywords.",
    )
    parser.add_argument(
        "--rss-urls",
        type=str,
        default="",
        help="Optional comma-separated direct public RSS 2.0 / Atom XML URLs.",
    )
    parser.add_argument(
        "--country",
        type=str,
        default="US",
        help="Two-letter iTunes Storefront country code (default: US).",
    )
    parser.add_argument(
        "--lang",
        type=str,
        default="",
        help="Optional ISO language prefix filter (e.g., en, es, de).",
    )
    parser.add_argument(
        "--explicit-filter",
        choices=SUPPORTED_EXPLICIT_FILTERS,
        default="all",
        help="Explicit advisory filter: all, clean, or explicit.",
    )
    parser.add_argument(
        "--min-episodes",
        type=int,
        default=1,
        help="Minimum episode count required (default: 1).",
    )
    parser.add_argument(
        "--only-active",
        action="store_true",
        help="Exclude dormant shows outside --active-within-days.",
    )
    parser.add_argument(
        "--active-within-days",
        type=int,
        default=90,
        help="Active window in days (1-730).",
    )
    parser.add_argument(
        "--max-itunes-results",
        type=int,
        default=15,
        help="Max shows fetched from Apple iTunes Search API (1-100).",
    )
    parser.add_argument(
        "--max-feeds",
        type=int,
        default=10,
        help="Max RSS/Atom feeds fetched and parsed (0-50).",
    )
    parser.add_argument(
        "--max-episodes-per-feed",
        type=int,
        default=5,
        help="Recent episodes extracted per feed (1-25).",
    )
    parser.add_argument(
        "--max-output-items",
        type=int,
        default=15,
        help="Max ranked podcasts returned (1-100).",
    )
    parser.add_argument(
        "--https-only-feeds",
        action="store_true",
        help="Disallow http:// RSS feed URLs and require https:// only.",
    )
    parser.add_argument(
        "--max-budget-usd",
        type=float,
        default=None,
        help="Optional finite PPE budget cap in USD.",
    )
    parser.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Stdout format for local CLI execution.",
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Optional file path to write the full JSON report.",
    )
    parser.add_argument(
        "--output-md",
        type=str,
        default=None,
        help="Optional file path to write PODCAST_INTEL_BRIEF.md.",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run as a JSON-RPC 2.0 stdio Model Context Protocol (MCP) server.",
    )
    return parser


def _config_from_cli_args(args: argparse.Namespace) -> RadarConfig:
    raw: Dict[str, Any] = {
        "rss_urls": args.rss_urls,
        "country": args.country,
        "lang": args.lang,
        "explicit_filter": args.explicit_filter,
        "min_episodes": args.min_episodes,
        "only_active": args.only_active,
        "active_within_days": args.active_within_days,
        "max_itunes_results": args.max_itunes_results,
        "max_feeds_to_fetch": args.max_feeds,
        "max_episodes_per_feed": args.max_episodes_per_feed,
        "max_output_items": args.max_output_items,
        "allow_http_feeds": not args.https_only_feeds,
    }
    if args.query is not None:
        raw["query"] = args.query
    if args.keywords is not None:
        raw["keywords"] = args.keywords
    if args.max_budget_usd is not None:
        raw["max_budget_usd"] = args.max_budget_usd

    return RadarConfig.from_input(
        raw,
        env_max_charge_usd=os.environ.get("ACTOR_MAX_TOTAL_CHARGE_USD"),
    )


def run_cli(
    argv: Optional[Sequence[str]] = None,
    engine: Optional[RadarEngine] = None,
) -> int:
    """Execute the standalone CLI or MCP stdio server."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.mcp:
        return run_mcp_stdio(engine=engine)

    config = _config_from_cli_args(args)
    active_engine = engine or RadarEngine()
    result = active_engine.run(config)
    summary = result.to_summary_dict()

    if args.output_json:
        out_json = Path(args.output_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(summary, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )

    if args.output_md:
        out_md = Path(args.output_md)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(result.markdown_brief, encoding="utf-8")

    if args.format == "markdown":
        sys.stdout.write(result.markdown_brief)
    else:
        sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return 0


async def run_apify_actor() -> None:
    """Run inside the Apify platform runtime with PPE charging and Dataset/KV outputs."""
    from apify import Actor  # type: ignore[import-not-found]

    async with Actor:
        raw_input = await Actor.get_input() or {}
        config = RadarConfig.from_input(
            raw_input,
            env_max_charge_usd=os.environ.get("ACTOR_MAX_TOTAL_CHARGE_USD"),
        )
        engine = RadarEngine()
        result = await asyncio.to_thread(engine.run, config)

        charge_fn = getattr(Actor, "charge", None)
        if callable(charge_fn):
            for event_name, count in result.billing.get("events", {}).items():
                if count > 0:
                    try:
                        await charge_fn(event_name=event_name, count=int(count))
                    except Exception as exc:  # pragma: no cover - platform SDK fallback
                        Actor.log.warning(
                            f"PPE charge warning for {event_name} x{count}: {exc}"
                        )

        if result.podcasts:
            await Actor.push_data([p.to_dict() for p in result.podcasts])

        await Actor.set_value("OUTPUT", result.to_summary_dict())
        await Actor.set_value(
            "PODCAST_INTEL_BRIEF.md",
            result.markdown_brief,
            content_type="text/markdown",
        )
        Actor.log.info(
            f"Completed Podcast RSS Intel run: discovered={result.total_discovered}, "
            f"feeds_parsed={result.total_feeds_parsed}, returned={result.total_returned}, "
            f"total_usd={result.billing.get('total_usd')}"
        )


def _should_use_apify_runtime(argv: Sequence[str]) -> bool:
    if argv:
        return False
    if os.environ.get("APIFY_IS_AT_HOME", "").strip().lower() in ("1", "true", "yes"):
        return True
    try:
        import apify  # noqa: F401  # type: ignore[import-not-found]
    except ImportError:
        return False
    return bool(os.environ.get("APIFY_DEFAULT_KEY_VALUE_STORE_ID"))


def main(argv: Optional[Sequence[str]] = None) -> int:
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if _should_use_apify_runtime(effective_argv):
        asyncio.run(run_apify_actor())
        return 0
    return run_cli(effective_argv)


if __name__ == "__main__":
    raise SystemExit(main())
