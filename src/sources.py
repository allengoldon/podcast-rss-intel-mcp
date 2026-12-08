"""Apple iTunes Podcast Search API adapter, RSS 2.0 / Atom XML parser, and Zero-PII intelligence extractors."""

from __future__ import annotations

import email.utils
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from src.models import EpisodeIntel, PodcastIntel

ITUNES_SEARCH_API_BASE: str = "https://itunes.apple.com/search"

ITUNES_NS: str = "http://www.itunes.com/dtds/podcast-1.0.dtd"
CONTENT_NS: str = "http://purl.org/rss/1.0/modules/content/"
DC_NS: str = "http://purl.org/dc/elements/1.1/"
ATOM_NS: str = "http://www.w3.org/2005/Atom"

_SCRIPT_STYLE_RE = re.compile(
    r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)\d{3,4}[\s.-]?\d{3,5}(?!\w)"
)
_UNSAFE_XML_DECL_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

# Deterministic public guest attribution patterns in episode titles/lead lines
_GUEST_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:^|\b)(?:guest|guests|featuring|feat\.?|ft\.?|interview\s+with)\s*[:\-]?\s+"
        r"([A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+){1,3})(?=\s*(?:$|[,;|(\[\-–—])|\s+(?:of|from|at|on|about|discusses|shares)\b)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwith\s+([A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+){1,2})(?=\s*(?:$|[,;|(\[\-–—])|\s+(?:of|from|at|on|about|discusses|shares)\b)"
    ),
)

_GUEST_STOPWORDS = frozenset(
    {
        "ai",
        "artificial",
        "intelligence",
        "chatgpt",
        "claude",
        "gemini",
        "openai",
        "anthropic",
        "google",
        "apple",
        "microsoft",
        "meta",
        "aws",
        "python",
        "podcast",
        "episode",
        "live",
        "part",
        "season",
        "update",
        "news",
        "special",
        "bonus",
        "recap",
        "team",
        "hosts",
        "host",
        "our",
        "the",
        "your",
        "this",
        "that",
        "how",
        "why",
        "what",
        "when",
    }
)

_TOPIC_TAXONOMY: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("AI & LLMs", ("artificial intelligence", "llm", "chatgpt", "claude", "gpt", "machine learning", "deep learning", "generative ai", "agentic")),
    ("Startups & Venture Capital", ("startup", "founder", "venture capital", "vc", "seed round", "series a", "fundraising", "entrepreneur")),
    ("SaaS & Product", ("saas", "b2b", "product management", "go-to-market", "gtm", "pricing", "retention", "plg")),
    ("Cybersecurity & Privacy", ("cybersecurity", "zero trust", "ransomware", "vulnerability", "infosec", "appsec", "cve", "soc")),
    ("Cloud & DevOps", ("kubernetes", "docker", "cloud", "aws", "terraform", "devops", "serverless", "observability")),
    ("Data & Analytics", ("data engineering", "warehouse", "lakehouse", "sql", "analytics", "etl", "rag", "vector")),
    ("Fintech & Markets", ("fintech", "payments", "banking", "macro", "investing", "economics", "treasury")),
    ("Biotech & Health", ("biotech", "clinical trial", "genomics", "pharma", "healthtech", "fda", "therapeutics")),
    ("Software Engineering", ("software engineering", "architecture", "api", "typescript", "python", "rust", "microservices")),
    ("Leadership & Growth", ("leadership", "executive", "management", "hiring", "culture", "marketing", "seo")),
)


def strip_html(raw: Optional[str]) -> str:
    """Convert raw HTML/CDATA text into clean normalized plain text."""
    if not raw:
        return ""
    text = _SCRIPT_STYLE_RE.sub(" ", str(raw))
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def scrub_pii(text: str) -> str:
    """Redact personal email addresses and telephone numbers from public text."""
    if not text:
        return ""
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def clean_public_text(raw: Optional[str], max_len: int = 480) -> str:
    """Strip HTML, redact any incidental email/phone PII, and truncate cleanly."""
    cleaned = scrub_pii(strip_html(raw))
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def format_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_pub_date_utc(raw: Optional[str]) -> Optional[datetime]:
    """Parse RFC 2822 RSS <pubDate> or ISO-8601 Atom dates into UTC datetime."""
    if not raw:
        return None
    text = str(raw).strip()
    if not text:
        return None

    # ISO-8601 first (Atom / iTunes releaseDate)
    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    # RFC 2822 RSS pubDate
    try:
        dt = email.utils.parsedate_to_datetime(text)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        pass

    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def parse_duration_seconds(raw: Optional[str]) -> Optional[int]:
    """Parse <itunes:duration> (HH:MM:SS, MM:SS, or raw seconds) into integer seconds."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    if ":" in text:
        parts = text.split(":")
        try:
            nums = [int(float(p.strip())) for p in parts]
        except ValueError:
            return None
        if any(n < 0 for n in nums):
            return None
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        if len(nums) == 3:
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
        return None

    try:
        secs = int(round(float(text)))
        return secs if secs >= 0 else None
    except ValueError:
        return None


def format_duration(seconds: Optional[int]) -> Optional[str]:
    if seconds is None or seconds < 0:
        return None
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def build_itunes_search_url(
    query: str,
    country: str = "US",
    limit: int = 15,
    explicit_filter: str = "all",
) -> str:
    """Build an official Apple iTunes Podcast Search API query URL."""
    params: Dict[str, Any] = {
        "media": "podcast",
        "entity": "podcast",
        "term": query.strip() or "podcast",
        "country": (country or "US").strip().upper()[:2],
        "limit": max(1, min(100, int(limit))),
    }
    if explicit_filter == "clean":
        params["explicit"] = "No"
    elif explicit_filter == "explicit":
        params["explicit"] = "Yes"
    return f"{ITUNES_SEARCH_API_BASE}?{urllib.parse.urlencode(params)}"


def extract_guest_mentions(title: str, summary: str = "") -> List[str]:
    """Extract likely public guest/speaker names from episode title and lead summary."""
    candidates: List[str] = []
    seen = set()
    probe_text = f"{title} | {summary[:220]}"
    for pattern in _GUEST_PATTERNS:
        for match in pattern.finditer(probe_text):
            raw_name = _WHITESPACE_RE.sub(" ", match.group(1)).strip(" .,:;-|")
            words = raw_name.split()
            if not (2 <= len(words) <= 4):
                continue
            if not all(w[0].isupper() for w in words):
                continue
            if any(w.lower() in _GUEST_STOPWORDS for w in words):
                continue
            if any(ch.isdigit() for ch in raw_name):
                continue
            safe_name = scrub_pii(raw_name)
            if "@" in safe_name or "[REDACTED" in safe_name:
                continue
            key = safe_name.lower()
            if key not in seen:
                seen.add(key)
                candidates.append(safe_name)
    return candidates[:4]


def extract_topic_tags(
    corpus: str,
    rss_categories: Sequence[str] = (),
    search_terms: Sequence[str] = (),
    max_tags: int = 8,
) -> List[str]:
    """Deterministically extract clean topic tags from RSS categories and text corpus."""
    tags: List[str] = []
    seen = set()

    def _add(tag: str) -> None:
        cleaned = scrub_pii(strip_html(tag)).strip()
        if not cleaned or len(cleaned) > 48:
            return
        key = cleaned.lower()
        if key in ("podcasts", "podcast", "all"):
            return
        if key not in seen:
            seen.add(key)
            tags.append(cleaned)

    for cat in rss_categories:
        _add(cat)

    lowered = corpus.lower()
    for label, triggers in _TOPIC_TAXONOMY:
        if any(tok in lowered for tok in triggers):
            _add(label)

    for term in search_terms:
        if term and term.lower() in lowered:
            _add(term)

    return tags[:max_tags]


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def _find_child_text(element: ET.Element, *names: str) -> str:
    """Return text of the first matching direct child regardless of XML namespace."""
    wanted = {n.lower() for n in names}
    for child in element:
        if _local_name(child.tag) in wanted:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _find_itunes_text(element: ET.Element, local_tag: str) -> str:
    target = f"{{{ITUNES_NS}}}{local_tag}"
    node = element.find(target)
    if node is not None:
        text = "".join(node.itertext()).strip()
        if text:
            return text
    return _find_child_text(element, local_tag)


def _extract_rss_categories(channel: ET.Element) -> List[str]:
    cats: List[str] = []
    seen = set()
    for child in channel:
        lname = _local_name(child.tag)
        if lname == "category":
            attr_text = (child.attrib.get("text") or child.attrib.get("term") or "").strip()
            val = attr_text or "".join(child.itertext()).strip()
            if val and val.lower() not in seen:
                seen.add(val.lower())
                cats.append(val)
            # Nested <itunes:category text="...">
            for sub in child:
                if _local_name(sub.tag) == "category":
                    sub_val = (sub.attrib.get("text") or "").strip()
                    if sub_val and sub_val.lower() not in seen:
                        seen.add(sub_val.lower())
                        cats.append(sub_val)
        elif lname == "keywords":
            kw_text = "".join(child.itertext()).strip()
            for part in kw_text.split(","):
                p = part.strip()
                if p and p.lower() not in seen:
                    seen.add(p.lower())
                    cats.append(p)
    return cats[:12]


def parse_podcast_xml(
    xml_text: str,
    feed_url: str,
    max_episodes: int = 5,
    search_terms: Sequence[str] = (),
) -> Dict[str, Any]:
    """Safely parse RSS 2.0 or Atom 1.0 podcast XML without XXE or PII leakage.

    Explicitly blocks ``<!DOCTYPE`` / ``<!ENTITY`` declarations and omits all
    owner/editor email nodes (``<itunes:owner>``, ``<itunes:email>``,
    ``<managingEditor>``, ``<webMaster>``).
    """
    if not xml_text or not xml_text.strip():
        raise ValueError("Empty XML feed payload.")
    if _UNSAFE_XML_DECL_RE.search(xml_text[:4096]):
        raise ValueError("Unsafe XML DOCTYPE/ENTITY declaration blocked.")

    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError as exc:
        raise ValueError(f"Malformed RSS/Atom XML: {exc}") from exc

    root_name = _local_name(root.tag)
    if root_name == "rss" or root.find("channel") is not None:
        return _parse_rss2_channel(root, feed_url, max_episodes, search_terms)
    if root_name == "feed":
        return _parse_atom_feed(root, feed_url, max_episodes, search_terms)
    raise ValueError(f"Unsupported XML feed root element <{root_name}>; expected RSS 2.0 or Atom.")


def _parse_rss2_channel(
    root: ET.Element,
    feed_url: str,
    max_episodes: int,
    search_terms: Sequence[str],
) -> Dict[str, Any]:
    channel = root.find("channel")
    if channel is None:
        raise ValueError("RSS 2.0 feed missing <channel> element.")

    title = clean_public_text(_find_child_text(channel, "title"), max_len=200)
    publisher = clean_public_text(
        _find_itunes_text(channel, "author")
        or _find_child_text(channel, "creator", "copyright"),
        max_len=140,
    )
    description = clean_public_text(
        _find_child_text(channel, "description")
        or _find_itunes_text(channel, "summary")
        or _find_itunes_text(channel, "subtitle"),
        max_len=520,
    )
    language = clean_public_text(_find_child_text(channel, "language"), max_len=24).lower()
    website_url = ""
    for link_el in channel.findall("link"):
        candidate = (link_el.text or "").strip()
        if candidate.startswith(("http://", "https://")):
            website_url = candidate
            break

    artwork_url = ""
    itunes_image = channel.find(f"{{{ITUNES_NS}}}image")
    if itunes_image is not None and itunes_image.attrib.get("href"):
        artwork_url = itunes_image.attrib["href"].strip()
    elif channel.find("image") is not None:
        img_url = channel.findtext("image/url") or ""
        artwork_url = img_url.strip()

    explicit_raw = _find_itunes_text(channel, "explicit").lower()
    explicit_rating = (
        "explicit" if explicit_raw in ("yes", "true", "explicit") else "clean"
    )

    rss_categories = _extract_rss_categories(channel)
    items = channel.findall("item")

    episode_dates: List[datetime] = []
    durations: List[int] = []
    episodes: List[EpisodeIntel] = []
    all_guests: List[str] = []
    seen_guests = set()

    for idx, item in enumerate(items):
        ep_title = clean_public_text(_find_child_text(item, "title"), max_len=220)
        pub_dt = parse_pub_date_utc(_find_child_text(item, "pubDate", "published", "updated"))
        if pub_dt is not None:
            episode_dates.append(pub_dt)

        dur_secs = parse_duration_seconds(_find_itunes_text(item, "duration"))
        if dur_secs is not None and dur_secs > 0:
            durations.append(dur_secs)

        if idx < max_episodes:
            raw_desc = (
                _find_child_text(item, "encoded")
                or _find_itunes_text(item, "summary")
                or _find_child_text(item, "description")
            )
            ep_summary = clean_public_text(raw_desc, max_len=360)
            ep_link = _find_child_text(item, "link")
            if not ep_link:
                enclosure = item.find("enclosure")
                if enclosure is not None:
                    ep_link = (enclosure.attrib.get("url") or "").strip()
            ep_type = (_find_itunes_text(item, "episodeType") or "full").strip().lower()
            ep_guests = extract_guest_mentions(ep_title, ep_summary)
            for g in ep_guests:
                if g.lower() not in seen_guests:
                    seen_guests.add(g.lower())
                    all_guests.append(g)
            ep_tags = extract_topic_tags(
                f"{ep_title} {ep_summary}",
                rss_categories=rss_categories,
                search_terms=search_terms,
                max_tags=5,
            )
            episodes.append(
                EpisodeIntel(
                    title=ep_title or "Untitled Episode",
                    published_at=format_utc_iso(pub_dt),
                    duration_seconds=dur_secs,
                    duration_formatted=format_duration(dur_secs),
                    summary=ep_summary,
                    episode_url=ep_link if ep_link.startswith(("http://", "https://")) else "",
                    episode_type=ep_type,
                    topic_tags=ep_tags,
                    guest_mentions=ep_guests,
                )
            )

    return {
        "feed_format": "rss2",
        "feed_url": feed_url,
        "show_title": title,
        "publisher_name": publisher,
        "description": description,
        "language": language,
        "website_url": website_url,
        "artwork_url": artwork_url,
        "explicit_rating": explicit_rating,
        "categories": rss_categories,
        "total_episodes": len(items),
        "episode_dates": episode_dates,
        "durations": durations,
        "episodes": episodes,
        "recent_guests": all_guests[:10],
    }


def _parse_atom_feed(
    root: ET.Element,
    feed_url: str,
    max_episodes: int,
    search_terms: Sequence[str],
) -> Dict[str, Any]:
    title = clean_public_text(_find_child_text(root, "title"), max_len=200)
    subtitle = clean_public_text(_find_child_text(root, "subtitle"), max_len=520)

    # Extract Atom <author><name> ONLY (never <email>)
    publisher = ""
    for child in root:
        if _local_name(child.tag) == "author":
            publisher = clean_public_text(_find_child_text(child, "name"), max_len=140)
            if publisher:
                break

    website_url = ""
    for child in root:
        if _local_name(child.tag) == "link":
            rel = (child.attrib.get("rel") or "alternate").lower()
            href = (child.attrib.get("href") or "").strip()
            if rel == "alternate" and href.startswith(("http://", "https://")):
                website_url = href
                break

    categories = _extract_rss_categories(root)
    entries = [c for c in root if _local_name(c.tag) == "entry"]

    episode_dates: List[datetime] = []
    durations: List[int] = []
    episodes: List[EpisodeIntel] = []
    all_guests: List[str] = []
    seen_guests = set()

    for idx, entry in enumerate(entries):
        ep_title = clean_public_text(_find_child_text(entry, "title"), max_len=220)
        pub_dt = parse_pub_date_utc(
            _find_child_text(entry, "published", "updated")
        )
        if pub_dt is not None:
            episode_dates.append(pub_dt)

        dur_secs = parse_duration_seconds(_find_itunes_text(entry, "duration"))
        if dur_secs is not None and dur_secs > 0:
            durations.append(dur_secs)

        if idx < max_episodes:
            raw_desc = (
                _find_child_text(entry, "content")
                or _find_child_text(entry, "summary")
            )
            ep_summary = clean_public_text(raw_desc, max_len=360)
            ep_link = ""
            for child in entry:
                if _local_name(child.tag) == "link":
                    href = (child.attrib.get("href") or "").strip()
                    if href.startswith(("http://", "https://")):
                        ep_link = href
                        break
            ep_guests = extract_guest_mentions(ep_title, ep_summary)
            for g in ep_guests:
                if g.lower() not in seen_guests:
                    seen_guests.add(g.lower())
                    all_guests.append(g)
            ep_tags = extract_topic_tags(
                f"{ep_title} {ep_summary}",
                rss_categories=categories,
                search_terms=search_terms,
                max_tags=5,
            )
            episodes.append(
                EpisodeIntel(
                    title=ep_title or "Untitled Episode",
                    published_at=format_utc_iso(pub_dt),
                    duration_seconds=dur_secs,
                    duration_formatted=format_duration(dur_secs),
                    summary=ep_summary,
                    episode_url=ep_link,
                    episode_type="full",
                    topic_tags=ep_tags,
                    guest_mentions=ep_guests,
                )
            )

    return {
        "feed_format": "atom",
        "feed_url": feed_url,
        "show_title": title,
        "publisher_name": publisher,
        "description": subtitle,
        "language": "",
        "website_url": website_url,
        "artwork_url": "",
        "explicit_rating": "clean",
        "categories": categories,
        "total_episodes": len(entries),
        "episode_dates": episode_dates,
        "durations": durations,
        "episodes": episodes,
        "recent_guests": all_guests[:10],
    }


def compute_cadence_and_activity(
    episode_dates: Sequence[datetime],
    durations: Sequence[int],
    now: datetime,
    latest_fallback: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Calculate update frequency, recency, average duration, and 0-100 activity score."""
    sorted_dates = sorted(
        {dt.astimezone(timezone.utc) for dt in episode_dates},
        reverse=True,
    )
    latest_dt = sorted_dates[0] if sorted_dates else latest_fallback

    days_since_last: Optional[int] = None
    if latest_dt is not None:
        delta_days = (now - latest_dt).total_seconds() / 86400.0
        days_since_last = max(0, int(round(delta_days)))

    cutoff_30 = now - timedelta(days=30)
    cutoff_90 = now - timedelta(days=90)
    ep_30 = sum(1 for dt in sorted_dates if dt >= cutoff_30)
    ep_90 = sum(1 for dt in sorted_dates if dt >= cutoff_90)

    avg_cadence_days: Optional[float] = None
    if len(sorted_dates) >= 2:
        sample = sorted_dates[:25]
        intervals = [
            max(0.1, (sample[i] - sample[i + 1]).total_seconds() / 86400.0)
            for i in range(len(sample) - 1)
        ]
        if intervals:
            avg_cadence_days = round(sum(intervals) / len(intervals), 1)

    avg_duration_min: Optional[float] = None
    if durations:
        avg_duration_min = round((sum(durations) / len(durations)) / 60.0, 1)

    # Activity tier classification
    if days_since_last is None:
        activity_tier = "unknown"
    elif days_since_last > 90:
        activity_tier = "dormant"
    elif avg_cadence_days is not None:
        if avg_cadence_days <= 2.5:
            activity_tier = "daily_active"
        elif avg_cadence_days <= 9.5:
            activity_tier = "weekly_active"
        elif avg_cadence_days <= 18.0:
            activity_tier = "biweekly_active"
        elif avg_cadence_days <= 38.0:
            activity_tier = "monthly_active"
        else:
            activity_tier = "quarterly_active"
    elif days_since_last <= 14:
        activity_tier = "recently_active"
    else:
        activity_tier = "active_catalog"

    # Activity score (0-100)
    recency_pts = 0.0
    if days_since_last is not None:
        if days_since_last <= 7:
            recency_pts = 45.0
        elif days_since_last <= 14:
            recency_pts = 38.0
        elif days_since_last <= 30:
            recency_pts = 30.0
        elif days_since_last <= 60:
            recency_pts = 20.0
        elif days_since_last <= 90:
            recency_pts = 12.0
        else:
            recency_pts = 3.0

    cadence_pts = 0.0
    if avg_cadence_days is not None:
        if avg_cadence_days <= 7.5:
            cadence_pts = 35.0
        elif avg_cadence_days <= 15.0:
            cadence_pts = 28.0
        elif avg_cadence_days <= 32.0:
            cadence_pts = 20.0
        elif avg_cadence_days <= 65.0:
            cadence_pts = 12.0
        else:
            cadence_pts = 6.0

    volume_pts = min(20.0, ep_90 * 2.5) if ep_90 > 0 else (5.0 if latest_dt else 0.0)
    activity_score = min(100.0, round(recency_pts + cadence_pts + volume_pts, 1))

    return {
        "latest_episode_at": format_utc_iso(latest_dt),
        "days_since_last_episode": days_since_last,
        "avg_cadence_days": avg_cadence_days,
        "episodes_last_30d": ep_30,
        "episodes_last_90d": ep_90,
        "avg_episode_duration_min": avg_duration_min,
        "activity_tier": activity_tier,
        "activity_score": activity_score,
    }


def podcast_from_itunes_item(item: Mapping[str, Any]) -> Optional[PodcastIntel]:
    """Normalize one Apple iTunes Search API podcast result into a Zero-PII PodcastIntel."""
    if not isinstance(item, Mapping):
        return None
    title = clean_public_text(str(item.get("collectionName") or item.get("trackName") or ""), max_len=200)
    if not title:
        return None

    itunes_id_raw = item.get("collectionId") or item.get("trackId")
    try:
        itunes_id = int(itunes_id_raw) if itunes_id_raw is not None else None
    except (TypeError, ValueError):
        itunes_id = None

    publisher = clean_public_text(str(item.get("artistName") or ""), max_len=140)
    primary_genre = clean_public_text(str(item.get("primaryGenreName") or "Podcast"), max_len=60)
    raw_genres = item.get("genres") if isinstance(item.get("genres"), list) else []
    genres = [
        clean_public_text(str(g), max_len=60)
        for g in raw_genres
        if str(g).strip() and str(g).strip().lower() != "podcasts"
    ]
    if primary_genre and primary_genre not in genres:
        genres.insert(0, primary_genre)

    advisory = str(item.get("contentAdvisoryRating") or "Clean").strip().lower()
    explicit_rating = "explicit" if "explicit" in advisory else "clean"

    try:
        total_eps = max(0, int(item.get("trackCount") or 0))
    except (TypeError, ValueError):
        total_eps = 0

    release_dt = parse_pub_date_utc(str(item.get("releaseDate") or ""))
    feed_url = str(item.get("feedUrl") or "").strip()
    apple_url = str(item.get("collectionViewUrl") or item.get("trackViewUrl") or "").strip()
    artwork_url = str(item.get("artworkUrl600") or item.get("artworkUrl100") or "").strip()
    country = str(item.get("country") or "").strip().upper()

    return PodcastIntel(
        source="itunes_search",
        itunes_id=itunes_id,
        show_title=title,
        publisher_name=publisher,
        description="",
        primary_genre=primary_genre or "Podcast",
        genres=genres[:8],
        language="",
        country=country,
        explicit_rating=explicit_rating,
        feed_url=feed_url,
        website_url="",
        apple_podcasts_url=apple_url,
        artwork_url=artwork_url,
        feed_format="itunes_only",
        feed_parsed=False,
        total_episodes=total_eps,
        latest_episode_at=format_utc_iso(release_dt),
    )


def get_supported_sources_catalog() -> Dict[str, Any]:
    """Static catalog of supported official APIs, feed standards, Zero-PII/SSRF controls, and DevPulse ecosystem links."""
    return {
        "sources": [
            {
                "id": "itunes_search",
                "name": "Apple iTunes Podcast Search API",
                "endpoint": ITUNES_SEARCH_API_BASE,
                "auth_required": False,
                "protocol": "HTTPS JSON",
                "license_or_terms": "Official public Apple iTunes Search API (media=podcast)",
            },
            {
                "id": "podcast_rss_atom",
                "name": "Public Podcast RSS 2.0 & Atom 1.0 XML Feeds",
                "endpoint": "Discovered via iTunes feedUrl or supplied via rssUrls",
                "auth_required": False,
                "protocol": "RSS 2.0 / Atom 1.0 XML (iTunes Podcast DTD)",
                "license_or_terms": "Public syndicated podcast RSS feeds only; no scraping or login bypass",
            },
        ],
        "compliance": {
            "zero_pii": (
                "Excludes <itunes:owner>, <itunes:email>, <managingEditor>, <webMaster>, and personal contact fields; "
                "scrubs incidental email addresses and telephone numbers from show/episode descriptions."
            ),
            "ssrf_protection": (
                "Enforces allowlisted HTTPS for itunes.apple.com, blocks private/loopback/CGNAT/link-local/IMDS IPs, "
                "rejects obfuscated IP literals, validates every HTTP redirect hop, and blocks XML DOCTYPE/ENTITY (XXE)."
            ),
        },
        "ecosystem": {
            "apify_store": "https://apify.com/devpulse_labs",
            "starter_kit": {
                "name": "MCP Production Starter Kit ($29/$49)",
                "url": "https://havsoul.gumroad.com/l/mcp-production-starter-kit",
                "description": (
                    "5 production-ready Python & TypeScript MCP server templates with SSRF DNS/redirect defense, "
                    "token-bucket rate limiting, prompt-injection sanitization, and micro-USD budget circuit breakers."
                ),
            },
        },
    }
