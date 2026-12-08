"""Data models and input normalization for Podcast RSS & Apple iTunes Intelligence Radar."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

SUPPORTED_EXPLICIT_FILTERS: Tuple[str, ...] = ("all", "clean", "explicit")
DEFAULT_USER_AGENT: str = (
    "PodcastRssIntelMCP/0.1 (+https://github.com/allengoldon/podcast-rss-intel-mcp)"
)


def _clean_string_list(value: Any) -> Tuple[str, ...]:
    """Normalize a list or comma-separated string into unique stripped strings."""
    if value is None:
        return ()
    items: Iterable[Any]
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, (list, tuple, set)):
        items = value
    else:
        return ()
    seen = set()
    cleaned: List[str] = []
    for raw in items:
        text = str(raw).strip()
        if not text:
            continue
        key = text.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
    return tuple(cleaned)


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "y", "on"):
        return True
    if text in ("0", "false", "no", "n", "off"):
        return False
    return default


def parse_optional_budget_usd(value: Any) -> Optional[float]:
    """Parse an optional budget limit in USD safely.

    Returns ``None`` when unlimited, empty, non-finite (e.g., ``float('inf')``
    from Apify Unlimited budget runs), or non-positive.
    """
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed <= 0.0:
        return None
    return parsed


@dataclass(frozen=True)
class RadarConfig:
    """Normalized execution configuration for Podcast RSS & Apple iTunes Intelligence."""

    query: str = "artificial intelligence"
    keywords: Tuple[str, ...] = ()
    rss_urls: Tuple[str, ...] = ()
    country: str = "US"
    lang: str = ""
    explicit_filter: str = "all"
    min_episodes: int = 1
    only_active: bool = False
    active_within_days: int = 90
    max_itunes_results: int = 15
    max_feeds_to_fetch: int = 10
    max_episodes_per_feed: int = 5
    max_output_items: int = 15
    allow_http_feeds: bool = True
    max_budget_usd: Optional[float] = None
    timeout_seconds: float = 15.0

    @property
    def search_terms(self) -> Tuple[str, ...]:
        """Deduplicated relevance matching terms combining query and keywords."""
        terms: List[str] = []
        seen = set()
        if self.query.strip():
            q = self.query.strip()
            seen.add(q.lower())
            terms.append(q)
        for kw in self.keywords:
            k = kw.strip()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                terms.append(k)
        return tuple(terms)

    @classmethod
    def from_input(
        cls,
        raw: Optional[Mapping[str, Any]] = None,
        env_max_charge_usd: Optional[str] = None,
    ) -> "RadarConfig":
        """Build a validated RadarConfig from Apify camelCase or CLI snake_case dict."""
        data: Mapping[str, Any] = raw or {}

        rss_urls = _clean_string_list(data.get("rssUrls", data.get("rss_urls")))
        has_query = "query" in data and data.get("query") is not None
        raw_query = str(data.get("query", "")).strip() if has_query else ""

        if not has_query and not rss_urls:
            query = "artificial intelligence"
        else:
            query = raw_query

        keywords = _clean_string_list(data.get("keywords"))

        raw_country = str(data.get("country", "US") or "US").strip().upper()
        country = raw_country[:2] if len(raw_country) >= 2 and raw_country[:2].isalpha() else "US"

        lang = str(data.get("lang", data.get("language", "")) or "").strip().lower()

        raw_explicit = str(
            data.get("explicitFilter", data.get("explicit_filter", "all")) or "all"
        ).strip().lower()
        explicit_filter = (
            raw_explicit if raw_explicit in SUPPORTED_EXPLICIT_FILTERS else "all"
        )

        min_episodes = _clamp_int(
            data.get("minEpisodes", data.get("min_episodes", 1)),
            default=1,
            minimum=0,
            maximum=10000,
        )
        only_active = _parse_bool(
            data.get("onlyActive", data.get("only_active")),
            default=False,
        )
        active_within_days = _clamp_int(
            data.get("activeWithinDays", data.get("active_within_days", 90)),
            default=90,
            minimum=1,
            maximum=730,
        )
        max_itunes_results = _clamp_int(
            data.get("maxItunesResults", data.get("max_itunes_results", 15)),
            default=15,
            minimum=1,
            maximum=100,
        )
        max_feeds_to_fetch = _clamp_int(
            data.get("maxFeedsToFetch", data.get("max_feeds_to_fetch", 10)),
            default=10,
            minimum=0,
            maximum=50,
        )
        max_episodes_per_feed = _clamp_int(
            data.get("maxEpisodesPerFeed", data.get("max_episodes_per_feed", 5)),
            default=5,
            minimum=1,
            maximum=25,
        )
        max_output_items = _clamp_int(
            data.get("maxOutputItems", data.get("max_output_items", 15)),
            default=15,
            minimum=1,
            maximum=100,
        )
        allow_http_feeds = _parse_bool(
            data.get("allowHttpFeeds", data.get("allow_http_feeds")),
            default=True,
        )

        explicit_usd = parse_optional_budget_usd(
            data.get("maxBudgetUsd", data.get("max_budget_usd"))
        )
        if explicit_usd is None:
            raw_cents = data.get("maxBudgetCents", data.get("max_budget_cents"))
            try:
                cents_val = int(raw_cents) if raw_cents is not None else 0
            except (TypeError, ValueError):
                cents_val = 0
            if cents_val > 0:
                explicit_usd = cents_val / 100.0

        env_usd = parse_optional_budget_usd(env_max_charge_usd)
        if explicit_usd is not None and env_usd is not None:
            max_budget_usd: Optional[float] = min(explicit_usd, env_usd)
        elif explicit_usd is not None:
            max_budget_usd = explicit_usd
        else:
            max_budget_usd = env_usd

        raw_timeout = data.get("timeoutSeconds", data.get("timeout_seconds", 15.0))
        try:
            timeout_seconds = float(raw_timeout)
            if not math.isfinite(timeout_seconds):
                timeout_seconds = 15.0
        except (TypeError, ValueError):
            timeout_seconds = 15.0
        timeout_seconds = max(3.0, min(60.0, timeout_seconds))

        return cls(
            query=query,
            keywords=keywords,
            rss_urls=rss_urls,
            country=country,
            lang=lang,
            explicit_filter=explicit_filter,
            min_episodes=min_episodes,
            only_active=only_active,
            active_within_days=active_within_days,
            max_itunes_results=max_itunes_results,
            max_feeds_to_fetch=max_feeds_to_fetch,
            max_episodes_per_feed=max_episodes_per_feed,
            max_output_items=max_output_items,
            allow_http_feeds=allow_http_feeds,
            max_budget_usd=max_budget_usd,
            timeout_seconds=timeout_seconds,
        )


@dataclass
class EpisodeIntel:
    """Normalized, PII-scrubbed podcast episode metadata."""

    title: str
    published_at: Optional[str] = None
    duration_seconds: Optional[int] = None
    duration_formatted: Optional[str] = None
    summary: str = ""
    episode_url: str = ""
    episode_type: str = "full"
    topic_tags: List[str] = field(default_factory=list)
    guest_mentions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PodcastIntel:
    """Normalized, Zero-PII podcast show & RSS cadence intelligence record."""

    source: str
    itunes_id: Optional[int]
    show_title: str
    publisher_name: str
    description: str
    primary_genre: str
    genres: List[str] = field(default_factory=list)
    language: str = ""
    country: str = ""
    explicit_rating: str = "clean"
    feed_url: str = ""
    website_url: str = ""
    apple_podcasts_url: str = ""
    artwork_url: str = ""
    feed_format: str = "itunes_only"
    feed_parsed: bool = False
    feed_error: Optional[str] = None
    total_episodes: int = 0
    latest_episode_at: Optional[str] = None
    days_since_last_episode: Optional[int] = None
    avg_cadence_days: Optional[float] = None
    episodes_last_30d: int = 0
    episodes_last_90d: int = 0
    avg_episode_duration_min: Optional[float] = None
    activity_tier: str = "unknown"
    activity_score: float = 0.0
    priority_score: float = 0.0
    matched_keywords: List[str] = field(default_factory=list)
    topic_tags: List[str] = field(default_factory=list)
    recent_guests: List[str] = field(default_factory=list)
    recent_episodes: List[EpisodeIntel] = field(default_factory=list)
    dedup_key: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["recent_episodes"] = [ep.to_dict() for ep in self.recent_episodes]
        return data


@dataclass
class SourceExecutionStat:
    """Per-source execution telemetry."""

    source: str
    source_name: str
    status: str
    requests_made: int = 0
    items_discovered: int = 0
    feeds_parsed: int = 0
    error: Optional[str] = None
    duration_ms: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RadarRunResult:
    """Complete output of a Podcast RSS & Apple iTunes Intelligence execution."""

    run_timestamp: str
    query_summary: Dict[str, Any]
    total_discovered: int
    total_feeds_parsed: int
    duplicates_removed: int
    total_returned: int
    budget_stopped: bool
    source_stats: List[SourceExecutionStat]
    billing: Dict[str, Any]
    podcasts: List[PodcastIntel]
    markdown_brief: str

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "run_timestamp": self.run_timestamp,
            "query_summary": self.query_summary,
            "total_discovered": self.total_discovered,
            "total_feeds_parsed": self.total_feeds_parsed,
            "duplicates_removed": self.duplicates_removed,
            "total_returned": self.total_returned,
            "budget_stopped": self.budget_stopped,
            "source_stats": [s.to_dict() for s in self.source_stats],
            "billing": self.billing,
            "podcasts": [p.to_dict() for p in self.podcasts],
        }
