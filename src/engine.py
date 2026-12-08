"""Core orchestration, RSS enrichment, cadence/priority scoring, deduplication, and PODCAST_INTEL_BRIEF.md generator."""

from __future__ import annotations

import re
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.billing import (
    BillingLedger,
    EVENT_ACTOR_START,
    EVENT_INTEL_EMITTED,
    EVENT_ITUNES_SEARCH,
    EVENT_RSS_PARSED,
)
from src.fetcher import FetchError, SSRFBlockedError, SafeHttpFetcher
from src.models import (
    PodcastIntel,
    RadarConfig,
    RadarRunResult,
    SourceExecutionStat,
)
from src.sources import (
    build_itunes_search_url,
    clean_public_text,
    compute_cadence_and_activity,
    extract_topic_tags,
    format_utc_iso,
    parse_podcast_xml,
    parse_pub_date_utc,
    podcast_from_itunes_item,
)

_NORM_RE = re.compile(r"[^a-z0-9]+")


def _normalize_text(text: str) -> str:
    return _NORM_RE.sub(" ", text.lower()).strip()


def _normalize_feed_url(url: str) -> str:
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    parsed = urllib.parse.urlsplit(cleaned)
    host = (parsed.hostname or "").lower().rstrip(".")
    path = parsed.path.rstrip("/") or "/"
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{host}{path}{query}"


def compute_dedup_key(podcast: PodcastIntel) -> str:
    """Compute a deterministic fingerprint to collapse duplicate feed URLs or show names."""
    norm_feed = _normalize_feed_url(podcast.feed_url)
    if norm_feed:
        return f"feed|{norm_feed}"
    if podcast.itunes_id is not None:
        return f"itunes|{podcast.itunes_id}"
    return f"show|{_normalize_text(podcast.show_title)[:100]}|{_normalize_text(podcast.publisher_name)[:60]}"


def score_podcast_intel(
    podcast: PodcastIntel,
    search_terms: Sequence[str],
    now: datetime,
) -> PodcastIntel:
    """Compute relevance, cadence/activity fallback, and overall 0-100 priority score."""
    if not podcast.feed_parsed:
        latest_dt = parse_pub_date_utc(podcast.latest_episode_at)
        cadence = compute_cadence_and_activity(
            episode_dates=[latest_dt] if latest_dt else [],
            durations=[],
            now=now,
            latest_fallback=latest_dt,
        )
        podcast.latest_episode_at = cadence["latest_episode_at"]
        podcast.days_since_last_episode = cadence["days_since_last_episode"]
        podcast.activity_tier = cadence["activity_tier"]
        podcast.activity_score = cadence["activity_score"]

    corpus_parts = [
        podcast.show_title,
        podcast.publisher_name,
        podcast.description,
        podcast.primary_genre,
        " ".join(podcast.genres),
        " ".join(podcast.topic_tags),
        " ".join(ep.title + " " + ep.summary for ep in podcast.recent_episodes),
    ]
    corpus = " ".join(part for part in corpus_parts if part)
    corpus_lower = corpus.lower()
    title_lower = podcast.show_title.lower()

    matched: List[str] = []
    for term in search_terms:
        if term.lower() in corpus_lower:
            matched.append(term)
    podcast.matched_keywords = matched

    if not podcast.topic_tags:
        podcast.topic_tags = extract_topic_tags(
            corpus,
            rss_categories=podcast.genres,
            search_terms=search_terms,
            max_tags=8,
        )

    # 1. Activity & recency signal (up to 45 pts)
    activity_pts = (podcast.activity_score / 100.0) * 45.0

    # 2. Query & keyword relevance (up to 30 pts)
    if search_terms:
        coverage = len(matched) / max(1, len(search_terms))
        title_hits = sum(1 for t in matched if t.lower() in title_lower)
        relevance_pts = min(30.0, 18.0 * coverage + min(12.0, 6.0 * title_hits))
    else:
        relevance_pts = 20.0

    # 3. Episode depth, guest richness & parsed RSS signal (up to 15 pts)
    depth_pts = 0.0
    if podcast.feed_parsed:
        depth_pts += 6.0
    if podcast.total_episodes >= 100:
        depth_pts += 5.0
    elif podcast.total_episodes >= 25:
        depth_pts += 3.5
    elif podcast.total_episodes >= 5:
        depth_pts += 2.0
    if podcast.recent_guests:
        depth_pts += min(4.0, len(podcast.recent_guests) * 1.0)

    # 4. Metadata completeness (up to 10 pts)
    meta_pts = 0.0
    if podcast.publisher_name:
        meta_pts += 2.5
    if podcast.description:
        meta_pts += 2.5
    if podcast.feed_url:
        meta_pts += 2.5
    if podcast.website_url or podcast.apple_podcasts_url:
        meta_pts += 2.5

    podcast.priority_score = min(
        100.0, round(activity_pts + relevance_pts + depth_pts + meta_pts, 1)
    )
    podcast.dedup_key = compute_dedup_key(podcast)
    return podcast


def deduplicate_podcasts(
    podcasts: Sequence[PodcastIntel],
) -> Tuple[List[PodcastIntel], int]:
    """Collapse duplicate podcasts by normalized feed URL, iTunes ID, or title+publisher."""
    by_key: Dict[str, PodcastIntel] = {}
    removed = 0
    for item in podcasts:
        key = item.dedup_key or compute_dedup_key(item)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = item
        else:
            removed += 1
            if (item.feed_parsed, item.priority_score, len(item.recent_episodes)) > (
                existing.feed_parsed,
                existing.priority_score,
                len(existing.recent_episodes),
            ):
                by_key[key] = item
    return list(by_key.values()), removed


def build_markdown_brief(
    run_timestamp: str,
    config: RadarConfig,
    source_stats: Sequence[SourceExecutionStat],
    podcasts: Sequence[PodcastIntel],
    billing: Dict[str, Any],
    duplicates_removed: int,
) -> str:
    """Render structured PODCAST_INTEL_BRIEF.md with cadence, guests, episodes, compliance, and CTA."""
    lines: List[str] = [
        "# Podcast RSS & Apple iTunes Intelligence Brief",
        "",
        f"- **Generated (UTC):** `{run_timestamp}`",
        f"- **Query:** `{config.query or '(Direct RSS Mode)'}` | **Country:** `{config.country}` | **Explicit:** `{config.explicit_filter}`",
        f"- **Keywords:** `{', '.join(config.keywords) or 'None'}` | **Direct RSS URLs:** `{len(config.rss_urls)}`",
        f"- **Shows Returned:** `{len(podcasts)}` (duplicates removed: `{duplicates_removed}`)",
        f"- **PPE Billing Summary:** `${billing.get('total_usd', 0.0):.6f} USD` (budget stopped: `{billing.get('budget_stopped', False)}`)",
        "",
        "## Source Coverage",
        "",
        "| Source | Status | Requests | Discovered | Feeds Parsed | Duration (ms) |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]

    for stat in source_stats:
        err_suffix = f" ({stat.error[:60]})" if stat.error else ""
        lines.append(
            f"| {stat.source_name} | {stat.status}{err_suffix} | {stat.requests_made} | "
            f"{stat.items_discovered} | {stat.feeds_parsed} | {stat.duration_ms} |"
        )

    lines.extend(["", "## Ranked Podcast & Cadence Matrix", ""])
    if not podcasts:
        lines.extend(
            [
                "_No matching public podcasts found for the current filters. Try broadening `query`, disabling `onlyActive`, or lowering `minEpisodes`._",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "| # | Priority | Activity | Cadence Tier | Avg Cadence | Episodes | Last Ep (Days) | Show |",
                "| ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |",
            ]
        )
        for idx, p in enumerate(podcasts, start=1):
            safe_title = p.show_title.replace("|", "/").strip()
            link = p.apple_podcasts_url or p.website_url or p.feed_url or "#"
            cadence_str = (
                f"{p.avg_cadence_days:.1f}d" if p.avg_cadence_days is not None else "n/a"
            )
            days_str = (
                str(p.days_since_last_episode)
                if p.days_since_last_episode is not None
                else "n/a"
            )
            lines.append(
                f"| {idx} | {p.priority_score:.1f} | {p.activity_score:.1f} | `{p.activity_tier}` | "
                f"{cadence_str} | {p.total_episodes} | {days_str} | [{safe_title}]({link}) |"
            )

        lines.extend(["", "## Show, Guest & Episode Intelligence Cards (Top 10)", ""])
        for idx, p in enumerate(podcasts[:10], start=1):
            tags_str = ", ".join(p.topic_tags) if p.topic_tags else "n/a"
            guests_str = ", ".join(p.recent_guests) if p.recent_guests else "None detected in recent titles"
            avg_dur = (
                f"{p.avg_episode_duration_min:.1f} min"
                if p.avg_episode_duration_min is not None
                else "n/a"
            )
            cadence_str = (
                f"every {p.avg_cadence_days:.1f}d"
                if p.avg_cadence_days is not None
                else "n/a"
            )
            lines.extend(
                [
                    f"### {idx}. {p.show_title}",
                    f"- **Publisher / Host Brand:** {p.publisher_name or 'N/A'} | **Genre:** {p.primary_genre} | **Language:** `{p.language or 'N/A'}`",
                    f"- **Activity & Cadence:** `{p.activity_tier}` (`activity={p.activity_score:.1f}/100`, `priority={p.priority_score:.1f}/100`) | Cadence: `{cadence_str}` | 30d/90d Episodes: `{p.episodes_last_30d}/{p.episodes_last_90d}` | Avg Duration: `{avg_dur}`",
                    f"- **Topic Tags:** `{tags_str}`",
                    f"- **Recent Public Guest Mentions:** {guests_str}",
                    f"- **Feed / Apple Links:** [RSS Feed]({p.feed_url or '#'})"
                    + (
                        f" | [Apple Podcasts]({p.apple_podcasts_url})"
                        if p.apple_podcasts_url
                        else ""
                    ),
                ]
            )
            if p.description:
                lines.append(f"- **Show Summary:** {p.description}")
            if p.recent_episodes:
                lines.append("- **Recent Episodes:**")
                for ep in p.recent_episodes[:3]:
                    ep_date = ep.published_at[:10] if ep.published_at else "unknown-date"
                    ep_dur = ep.duration_formatted or "n/a"
                    ep_guests = (
                        f" — Guests: {', '.join(ep.guest_mentions)}"
                        if ep.guest_mentions
                        else ""
                    )
                    lines.append(
                        f"  - `{ep_date}` ({ep_dur}) **{ep.title}**{ep_guests}"
                        + (f": {ep.summary[:160]}" if ep.summary else "")
                    )
            lines.append("")

    lines.extend(
        [
            "## Compliance & Governance",
            "",
            "- **Zero-PII Extraction:** Excludes `<itunes:owner>`, `<itunes:email>`, `<managingEditor>`, and `<webMaster>`; scrubs incidental email addresses and phone numbers from all show and episode text.",
            "- **SSRF & XXE Defense:** Enforces allowlisted HTTPS on `itunes.apple.com`, validates public-IP DNS resolutions and every HTTP redirect hop on RSS feeds, and blocks `<!DOCTYPE`/`<!ENTITY` XML payloads.",
            "",
            "## DevPulse Labs MCP & Apify Ecosystem",
            "",
            "- **Hosted Apify Store & Cloud MCP Actors:** Explore our full suite of zero-PII public intelligence Actors at [https://apify.com/devpulse_labs](https://apify.com/devpulse_labs).",
            "- **Build Your Own Production MCP Server:** Get our **MCP Production Starter Kit ($29/$49)** (5 Python & TypeScript MCP templates with SSRF protection, rate limiting, and micro-USD budget circuit breakers) at [https://havsoul.gumroad.com/l/mcp-production-starter-kit](https://havsoul.gumroad.com/l/mcp-production-starter-kit).",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


class RadarEngine:
    """Coordinates Apple iTunes Podcast Search, RSS 2.0/Atom parsing, PPE billing, and brief output."""

    def __init__(
        self,
        fetcher: Optional[SafeHttpFetcher] = None,
        now_provider: Optional[Callable[[], datetime]] = None,
        charge_callback: Optional[Callable[[str, int], None]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._fetcher = fetcher
        self._now_provider = now_provider or (lambda: datetime.now(timezone.utc))
        self._charge_callback = charge_callback
        self._sleep = sleep_fn

    def run(self, config: RadarConfig) -> RadarRunResult:
        now = self._now_provider().astimezone(timezone.utc)
        run_timestamp = format_utc_iso(now) or ""
        fetcher = self._fetcher or SafeHttpFetcher(
            timeout_seconds=config.timeout_seconds,
            allow_http_feeds=config.allow_http_feeds,
            sleep_fn=self._sleep,
        )
        ledger = BillingLedger(
            max_budget_usd=config.max_budget_usd,
            charge_callback=self._charge_callback,
        )

        source_stats: List[SourceExecutionStat] = []
        discovered: List[PodcastIntel] = []

        # Start event
        if ledger.charge(EVENT_ACTOR_START, 1):
            # 1. Direct RSS URLs provided by caller
            if config.rss_urls:
                for raw_url in config.rss_urls:
                    discovered.append(
                        PodcastIntel(
                            source="direct_rss",
                            itunes_id=None,
                            show_title=clean_public_text(raw_url, max_len=140),
                            publisher_name="",
                            description="",
                            primary_genre="Podcast",
                            feed_url=raw_url.strip(),
                        )
                    )

            # 2. Apple iTunes Podcast Search API discovery
            if config.query.strip():
                t0 = time.monotonic()
                itunes_stat = SourceExecutionStat(
                    source="itunes_search",
                    source_name="Apple iTunes Podcast Search API",
                    status="ok",
                )
                if ledger.charge(EVENT_ITUNES_SEARCH, 1):
                    itunes_stat.requests_made = 1
                    try:
                        search_url = build_itunes_search_url(
                            query=config.query,
                            country=config.country,
                            limit=config.max_itunes_results,
                            explicit_filter=config.explicit_filter,
                        )
                        payload = fetcher.get_json(search_url)
                        raw_results = (
                            payload.get("results", [])
                            if isinstance(payload, dict)
                            else []
                        )
                        for item in raw_results:
                            podcast = podcast_from_itunes_item(item)
                            if podcast is not None:
                                discovered.append(podcast)
                                itunes_stat.items_discovered += 1
                    except FetchError as exc:
                        itunes_stat.status = "error"
                        itunes_stat.error = str(exc)
                else:
                    itunes_stat.status = "budget_stopped"
                itunes_stat.duration_ms = int((time.monotonic() - t0) * 1000)
                source_stats.append(itunes_stat)

        total_discovered = len(discovered)

        # Deduplicate discovered records before expensive RSS fetches
        deduped_candidates, dups_before_fetch = deduplicate_podcasts(discovered)

        # 3. Parse RSS 2.0 / Atom XML feeds (up to max_feeds_to_fetch & budget)
        rss_t0 = time.monotonic()
        rss_stat = SourceExecutionStat(
            source="podcast_rss_atom",
            source_name="Public Podcast RSS 2.0 / Atom XML Feeds",
            status="ok",
        )
        rss_errors: List[str] = []
        feeds_attempted = 0

        for podcast in deduped_candidates:
            if not podcast.feed_url:
                continue
            if feeds_attempted >= config.max_feeds_to_fetch:
                break
            if not ledger.can_afford(EVENT_RSS_PARSED, 1):
                ledger.charge(EVENT_RSS_PARSED, 1)  # flips budget_stopped
                rss_stat.status = "budget_stopped"
                break

            feeds_attempted += 1
            rss_stat.requests_made += 1
            try:
                final_url, xml_text = fetcher.get_xml_text(podcast.feed_url)
                parsed = parse_podcast_xml(
                    xml_text=xml_text,
                    feed_url=final_url,
                    max_episodes=config.max_episodes_per_feed,
                    search_terms=config.search_terms,
                )
                ledger.charge(EVENT_RSS_PARSED, 1)
                rss_stat.feeds_parsed += 1
                _merge_rss_into_podcast(podcast, parsed, now, config.search_terms)
            except (SSRFBlockedError, FetchError, ValueError) as exc:
                podcast.feed_error = str(exc)
                rss_errors.append(f"{podcast.feed_url}: {exc}")

        if rss_stat.requests_made == 0 and rss_stat.status == "ok":
            rss_stat.status = "skipped"
        elif rss_errors and rss_stat.feeds_parsed == 0:
            rss_stat.status = "error"
            rss_stat.error = rss_errors[0][:140]
        elif rss_errors:
            rss_stat.status = "partial"
            rss_stat.error = f"{len(rss_errors)} feed(s) failed ({rss_errors[0][:90]})"
        rss_stat.items_discovered = len(deduped_candidates)
        rss_stat.duration_ms = int((time.monotonic() - rss_t0) * 1000)
        source_stats.append(rss_stat)

        # 4. Score, filter, re-dedup (e.g. redirect canonical feed_url) & sort
        scored: List[PodcastIntel] = []
        for podcast in deduped_candidates:
            score_podcast_intel(podcast, config.search_terms, now)
            if not _passes_filters(podcast, config):
                continue
            scored.append(podcast)

        unique_scored, dups_after_fetch = deduplicate_podcasts(scored)
        duplicates_removed = dups_before_fetch + dups_after_fetch
        unique_scored.sort(
            key=lambda p: (p.priority_score, p.activity_score, p.total_episodes),
            reverse=True,
        )

        # 5. Charge output emission events respecting budget
        emitted: List[PodcastIntel] = []
        for podcast in unique_scored[: config.max_output_items]:
            if not ledger.charge(EVENT_INTEL_EMITTED, 1):
                break
            emitted.append(podcast)

        billing_dict = ledger.to_dict()
        markdown_brief = build_markdown_brief(
            run_timestamp=run_timestamp,
            config=config,
            source_stats=source_stats,
            podcasts=emitted,
            billing=billing_dict,
            duplicates_removed=duplicates_removed,
        )

        return RadarRunResult(
            run_timestamp=run_timestamp,
            query_summary={
                "query": config.query,
                "keywords": list(config.keywords),
                "rss_urls": list(config.rss_urls),
                "country": config.country,
                "lang": config.lang,
                "explicit_filter": config.explicit_filter,
                "min_episodes": config.min_episodes,
                "only_active": config.only_active,
                "active_within_days": config.active_within_days,
                "max_feeds_to_fetch": config.max_feeds_to_fetch,
                "max_output_items": config.max_output_items,
            },
            total_discovered=total_discovered,
            total_feeds_parsed=rss_stat.feeds_parsed,
            duplicates_removed=duplicates_removed,
            total_returned=len(emitted),
            budget_stopped=ledger.budget_stopped,
            source_stats=source_stats,
            billing=billing_dict,
            podcasts=emitted,
            markdown_brief=markdown_brief,
        )


def _merge_rss_into_podcast(
    podcast: PodcastIntel,
    parsed: Dict[str, Any],
    now: datetime,
    search_terms: Sequence[str],
) -> None:
    """Enrich a PodcastIntel record with parsed RSS 2.0 / Atom channel & episode metrics."""
    podcast.feed_parsed = True
    podcast.feed_format = str(parsed.get("feed_format") or "rss2")
    podcast.feed_url = str(parsed.get("feed_url") or podcast.feed_url)

    if parsed.get("show_title") and (
        podcast.source == "direct_rss" or not podcast.show_title
    ):
        podcast.show_title = str(parsed["show_title"])
    if parsed.get("publisher_name") and not podcast.publisher_name:
        podcast.publisher_name = str(parsed["publisher_name"])
    if parsed.get("description"):
        podcast.description = str(parsed["description"])
    if parsed.get("language"):
        podcast.language = str(parsed["language"])
    if parsed.get("website_url"):
        podcast.website_url = str(parsed["website_url"])
    if parsed.get("artwork_url") and not podcast.artwork_url:
        podcast.artwork_url = str(parsed["artwork_url"])
    if parsed.get("explicit_rating") == "explicit":
        podcast.explicit_rating = "explicit"

    rss_total = int(parsed.get("total_episodes") or 0)
    if rss_total > 0:
        podcast.total_episodes = max(podcast.total_episodes, rss_total)

    rss_cats = list(parsed.get("categories") or [])
    for cat in rss_cats:
        if cat not in podcast.genres and len(podcast.genres) < 10:
            podcast.genres.append(cat)
    if podcast.primary_genre in ("", "Podcast") and podcast.genres:
        podcast.primary_genre = podcast.genres[0]

    latest_fallback = parse_pub_date_utc(podcast.latest_episode_at)
    cadence = compute_cadence_and_activity(
        episode_dates=parsed.get("episode_dates") or [],
        durations=parsed.get("durations") or [],
        now=now,
        latest_fallback=latest_fallback,
    )
    podcast.latest_episode_at = cadence["latest_episode_at"]
    podcast.days_since_last_episode = cadence["days_since_last_episode"]
    podcast.avg_cadence_days = cadence["avg_cadence_days"]
    podcast.episodes_last_30d = cadence["episodes_last_30d"]
    podcast.episodes_last_90d = cadence["episodes_last_90d"]
    podcast.avg_episode_duration_min = cadence["avg_episode_duration_min"]
    podcast.activity_tier = cadence["activity_tier"]
    podcast.activity_score = cadence["activity_score"]

    podcast.recent_episodes = list(parsed.get("episodes") or [])
    podcast.recent_guests = list(parsed.get("recent_guests") or [])

    ep_corpus = " ".join(ep.title + " " + ep.summary for ep in podcast.recent_episodes)
    podcast.topic_tags = extract_topic_tags(
        f"{podcast.show_title} {podcast.description} {ep_corpus}",
        rss_categories=podcast.genres,
        search_terms=search_terms,
        max_tags=8,
    )


def _passes_filters(podcast: PodcastIntel, config: RadarConfig) -> bool:
    if config.explicit_filter != "all" and podcast.explicit_rating != config.explicit_filter:
        return False
    if podcast.total_episodes < config.min_episodes:
        return False
    if config.lang:
        lang_norm = podcast.language.lower()
        if lang_norm and not lang_norm.startswith(config.lang.lower()):
            return False
    if config.only_active:
        if (
            podcast.days_since_last_episode is None
            or podcast.days_since_last_episode > config.active_within_days
        ):
            return False
    return True
