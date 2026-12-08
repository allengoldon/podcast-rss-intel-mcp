"""Unit tests for iTunes/RSS/Atom parsing, Zero-PII scrubbing, cadence scoring, and engine brief output."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.engine import RadarEngine
from src.fetcher import SSRFBlockedError
from src.models import RadarConfig
from src.sources import (
    extract_guest_mentions,
    parse_duration_seconds,
    parse_podcast_xml,
    scrub_pii,
)

SAMPLE_RSS2_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Founders &amp; Frontier AI</title>
    <link>https://frontierai.example.org</link>
    <language>en-us</language>
    <managingEditor>private-editor@example.org (Private Editor)</managingEditor>
    <itunes:author>Frontier Media Group</itunes:author>
    <itunes:owner>
      <itunes:name>Secret Owner</itunes:name>
      <itunes:email>owner-secret@example.org</itunes:email>
    </itunes:owner>
    <itunes:explicit>no</itunes:explicit>
    <itunes:category text="Technology">
      <itunes:category text="Artificial Intelligence"/>
    </itunes:category>
    <description>Weekly interviews with AI founders. Contact host@example.org or +1 415-555-0199.</description>
    <item>
      <title>Agentic Workflows in Production with Elena Rostova</title>
      <pubDate>Mon, 07 Dec 2026 14:00:00 GMT</pubDate>
      <itunes:duration>01:02:30</itunes:duration>
      <link>https://frontierai.example.org/ep-102</link>
      <description>&lt;p&gt;Deep dive into LLM evaluation. Reach producer@example.org.&lt;/p&gt;</description>
    </item>
    <item>
      <title>Scaling Inference Clusters feat. Marcus Vance</title>
      <pubDate>Mon, 30 Nov 2026 14:00:00 GMT</pubDate>
      <itunes:duration>48:15</itunes:duration>
      <link>https://frontierai.example.org/ep-101</link>
      <description>Distributed GPU orchestration and SaaS unit economics.</description>
    </item>
    <item>
      <title>AI Governance Update</title>
      <pubDate>Mon, 23 Nov 2026 14:00:00 GMT</pubDate>
      <itunes:duration>1800</itunes:duration>
      <description>Policy roundup with no external guests.</description>
    </item>
  </channel>
</rss>
"""

SAMPLE_ATOM_XML = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <title>Cloud Security Dispatch</title>
  <subtitle>Zero-trust engineering stories. Call 555-867-5309.</subtitle>
  <link rel="alternate" href="https://secdispatch.example.org"/>
  <author>
    <name>SecOps Collective</name>
    <email>private-author@example.org</email>
  </author>
  <entry>
    <title>Ransomware Defense Guest: Priya Nair</title>
    <published>2026-12-01T10:00:00Z</published>
    <itunes:duration>35:00</itunes:duration>
    <link href="https://secdispatch.example.org/ep-42"/>
    <summary>Kubernetes hardening and CVE triage.</summary>
  </entry>
</feed>
"""


class _StubFetcher:
    def __init__(self, itunes_payload=None, feeds=None) -> None:
        self._itunes_payload = itunes_payload or {"results": []}
        self._feeds = feeds or {}

    def get_json(self, url: str):
        return self._itunes_payload

    def get_xml_text(self, url: str):
        if "127.0.0.1" in url:
            raise SSRFBlockedError("Blocked loopback SSRF attempt.")
        if url not in self._feeds:
            raise RuntimeError(f"Unexpected feed url: {url}")
        return url, self._feeds[url]


class TestSourcesAndEngine(unittest.TestCase):
    def test_duration_and_pii_scrubbing(self) -> None:
        self.assertEqual(parse_duration_seconds("01:02:30"), 3750)
        self.assertEqual(parse_duration_seconds("48:15"), 2895)
        self.assertEqual(parse_duration_seconds("1800"), 1800)
        self.assertIsNone(parse_duration_seconds("invalid"))

        scrubbed = scrub_pii("Email founder@acme.io or call +1 415-555-0199 today.")
        self.assertNotIn("founder@acme.io", scrubbed)
        self.assertNotIn("415-555-0199", scrubbed)
        self.assertIn("[REDACTED_EMAIL]", scrubbed)
        self.assertIn("[REDACTED_PHONE]", scrubbed)

    def test_guest_extraction_ignores_non_person_topics(self) -> None:
        guests = extract_guest_mentions("Building RAG Pipelines with Elena Rostova")
        self.assertEqual(guests, ["Elena Rostova"])
        self.assertEqual(extract_guest_mentions("Building Apps with Python"), [])
        self.assertEqual(extract_guest_mentions("Scaling AI with ChatGPT"), [])

    def test_xxe_doctype_blocked(self) -> None:
        xxe = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss><channel><title>&xxe;</title></channel></rss>'
        with self.assertRaises(ValueError):
            parse_podcast_xml(xxe, "https://feeds.example.org/xxe.xml")

    def test_parse_rss2_and_atom_zero_pii(self) -> None:
        rss_parsed = parse_podcast_xml(
            SAMPLE_RSS2_XML,
            "https://feeds.example.org/frontier.xml",
            max_episodes=5,
            search_terms=["AI", "LLM"],
        )
        self.assertEqual(rss_parsed["feed_format"], "rss2")
        self.assertEqual(rss_parsed["total_episodes"], 3)
        self.assertIn("Elena Rostova", rss_parsed["recent_guests"])
        self.assertIn("Marcus Vance", rss_parsed["recent_guests"])
        serialized = str(rss_parsed)
        self.assertNotIn("owner-secret@example.org", serialized)
        self.assertNotIn("private-editor@example.org", serialized)
        self.assertNotIn("host@example.org", serialized)
        self.assertNotIn("producer@example.org", serialized)
        self.assertNotIn("415-555-0199", serialized)

        atom_parsed = parse_podcast_xml(
            SAMPLE_ATOM_XML,
            "https://secdispatch.example.org/atom.xml",
            max_episodes=5,
        )
        self.assertEqual(atom_parsed["feed_format"], "atom")
        self.assertEqual(atom_parsed["publisher_name"], "SecOps Collective")
        self.assertEqual(atom_parsed["recent_guests"], ["Priya Nair"])
        self.assertNotIn("private-author@example.org", str(atom_parsed))
        self.assertNotIn("555-867-5309", str(atom_parsed))

    def test_engine_end_to_end_dedup_scoring_and_brief(self) -> None:
        now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
        itunes_payload = {
            "resultCount": 2,
            "results": [
                {
                    "collectionId": 1001,
                    "collectionName": "Founders & Frontier AI",
                    "artistName": "Frontier Media Group",
                    "feedUrl": "https://feeds.example.org/frontier.xml",
                    "primaryGenreName": "Technology",
                    "genres": ["Technology", "Podcasts"],
                    "trackCount": 3,
                    "releaseDate": "2026-12-07T14:00:00Z",
                    "country": "USA",
                    "collectionViewUrl": "https://podcasts.apple.com/us/podcast/id1001",
                    "contentAdvisoryRating": "Clean",
                },
                {
                    "collectionId": 1001,  # duplicate entry
                    "collectionName": "Founders & Frontier AI",
                    "artistName": "Frontier Media Group",
                    "feedUrl": "https://feeds.example.org/frontier.xml/",
                    "primaryGenreName": "Technology",
                    "trackCount": 3,
                    "releaseDate": "2026-12-07T14:00:00Z",
                },
            ],
        }
        fetcher = _StubFetcher(
            itunes_payload=itunes_payload,
            feeds={
                "https://feeds.example.org/frontier.xml": SAMPLE_RSS2_XML,
                "https://secdispatch.example.org/atom.xml": SAMPLE_ATOM_XML,
            },
        )
        engine = RadarEngine(fetcher=fetcher, now_provider=lambda: now)
        config = RadarConfig.from_input(
            {
                "query": "AI",
                "keywords": ["LLM", "founder"],
                "rssUrls": [
                    "https://secdispatch.example.org/atom.xml",
                    "http://127.0.0.1/ssrf.xml",
                ],
                "minEpisodes": 0,
                "maxFeedsToFetch": 5,
                "maxOutputItems": 10,
            }
        )
        result = engine.run(config)
        self.assertEqual(result.duplicates_removed, 1)
        self.assertEqual(result.total_feeds_parsed, 2)
        self.assertEqual(result.total_returned, 3)

        top = result.podcasts[0]
        self.assertEqual(top.show_title, "Founders & Frontier AI")
        self.assertEqual(top.activity_tier, "weekly_active")
        self.assertEqual(top.avg_cadence_days, 7.0)
        self.assertEqual(top.episodes_last_30d, 3)
        self.assertGreater(top.activity_score, 75.0)
        self.assertIn("Elena Rostova", top.recent_guests)

        # Verify SSRF failed feed stayed isolated and didn't crash the run
        ssrf_item = [p for p in result.podcasts if "127.0.0.1" in p.feed_url][0]
        self.assertFalse(ssrf_item.feed_parsed)
        self.assertIn("Blocked loopback", ssrf_item.feed_error or "")

        # Verify billing & CTA presence in PODCAST_INTEL_BRIEF.md
        self.assertEqual(result.billing["events"]["apify-actor-start"], 1)
        self.assertEqual(result.billing["events"]["itunes-podcast-search"], 1)
        self.assertEqual(result.billing["events"]["podcast-rss-parsed"], 2)
        self.assertEqual(result.billing["events"]["podcast-intel-emitted"], 3)
        self.assertEqual(result.billing["total_micro_usd"], 5_000 + 8_000 + 20_000 + 9_000)

        self.assertIn("Podcast RSS & Apple iTunes Intelligence Brief", result.markdown_brief)
        self.assertIn("https://apify.com/devpulse_labs", result.markdown_brief)
        self.assertIn("MCP Production Starter Kit ($29/$49)", result.markdown_brief)
        self.assertNotIn("owner-secret@example.org", result.markdown_brief)

    def test_only_active_and_budget_stop_filters(self) -> None:
        now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
        fetcher = _StubFetcher(
            itunes_payload={
                "results": [
                    {
                        "collectionId": 2001,
                        "collectionName": "Dormant AI Show",
                        "artistName": "Old Lab",
                        "feedUrl": "https://feeds.example.org/dormant.xml",
                        "trackCount": 12,
                        "releaseDate": "2024-01-10T00:00:00Z",
                    }
                ]
            },
            feeds={},
        )
        engine = RadarEngine(fetcher=fetcher, now_provider=lambda: now)
        # Dormant show filtered out by onlyActive
        res_active = engine.run(
            RadarConfig.from_input(
                {"query": "AI", "onlyActive": True, "activeWithinDays": 90, "maxFeedsToFetch": 0}
            )
        )
        self.assertEqual(res_active.total_returned, 0)

        # Tiny budget stops RSS parsing after iTunes search
        res_budget = engine.run(
            RadarConfig.from_input(
                {"query": "AI", "maxFeedsToFetch": 2, "maxBudgetCents": 2}
            )
        )
        self.assertTrue(res_budget.budget_stopped)
        self.assertEqual(res_budget.total_feeds_parsed, 0)


if __name__ == "__main__":
    unittest.main()
