# Podcast RSS & Apple iTunes Show & Guest Intelligence Radar MCP
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-allengoldon-podcast-rss-intel-mcp-6df06d64/badge.svg)](https://www.tensorblock.co/mcp/servers/github-allengoldon-podcast-rss-intel-mcp-6df06d64)


Discover podcasts via the official **Apple iTunes Podcast Search API** (`itunes.apple.com/search?media=podcast`) and parse public **RSS 2.0 / Atom 1.0 XML** feeds from a single Apify Actor, standalone CLI, or **Model Context Protocol (MCP)** stdio server.

> **Run 24×7 Hosted or Upgrade Your Workflow:**
> - **Run Hosted on Apify Store / Cloud MCP:** [Apify Store (`devpulse_labs/podcast-rss-intel-mcp`)](https://apify.com/devpulse_labs/podcast-rss-intel-mcp) · [One-Click Hosted MCP (`mcp.apify.com`)](https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp) · [GitHub Source](https://github.com/allengoldon/podcast-rss-intel-mcp)
> - **Ship Production Media & Content Intelligence MCP Servers Faster?** → [**MCP Production Starter Kit ($29 Solo / $49 Team)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit)
> - **Get All 10+ Engineering, GEO, DevSecOps & MCP Kits (Save 60%+):** → [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle)
> - **Enforce Automated GitHub CI/CD PR Blocking Gates:** → [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate)

Built for B2B podcast PR/guest booking teams, AI research agents, media analysts, and creator intelligence workflows that need update cadence scoring, episode summaries, durations, topic tags, and Zero-PII public guest mentions without scraping or API keys.

---

## Live Sample Output (Real Engine JSON + `PODCAST_INTEL_BRIEF.md`)

Running `podcast-rss-intel-mcp` measures real show cadence, recent episode velocity, topic clusters, and public guest appearances directly from Apple iTunes & RSS:

```json
{
  "source": "itunes+rss",
  "show_title": "Latent Space: The AI Engineer Podcast",
  "publisher_name": "swyx & Alessio",
  "primary_genre": "Technology",
  "total_episodes": 164,
  "days_since_last_episode": 4,
  "avg_cadence_days": 6.8,
  "avg_episode_duration_min": 58.4,
  "activity_tier": "weekly_active",
  "activity_score": 91.0,
  "priority_score": 93.5,
  "topic_tags": ["ai_agents", "mcp", "llm_infra"],
  "recent_guests": ["Simon Willison", "Harrison Chase"],
  "feed_url": "https://api.substack.com/feed/podcast/1084089.rss"
}
```

Sample `PODCAST_INTEL_BRIEF.md` Ranked Cadence Matrix:

| # | Priority | Activity | Cadence Tier | Avg Cadence | Episodes | Last Ep (Days) | Show |
| ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |
| 1 | 93.5 | 91.0 | `weekly_active` | 6.8d | 164 | 4 | [Latent Space: The AI Engineer Podcast](https://api.substack.com/feed/podcast/1084089.rss) |

---

## Key Capabilities

- **100% Official Public Endpoints (Zero API Keys, Zero Scraping):**
  - **Apple iTunes Podcast Search API:** `https://itunes.apple.com/search?media=podcast&entity=podcast`
  - **Public Podcast RSS 2.0 & Atom 1.0 XML Feeds:** Parses syndicated RSS/Atom channels (`itunes:*`, `content:encoded`, `dc:creator`) discovered via `feedUrl` or passed directly via `rssUrls`.
- **Update Cadence & Activity Scoring (0–100):** Computes average release cadence (days between episodes), 30-day & 90-day episode velocity, average episode duration, and classifies shows into `daily_active`, `weekly_active`, `biweekly_active`, `monthly_active`, `quarterly_active`, or `dormant`.
- **Episode Summaries, Topic Tags & Public Guest Mentions:** Extracts recent episode titles, durations (`HH:MM:SS` / `MM:SS` / seconds), cleaned summaries, topic taxonomy tags, and public episode guest attributions (e.g., `with <Guest>`, `feat. <Guest>`, `Guest: <Guest>`).
- **Executive Markdown Brief (`PODCAST_INTEL_BRIEF.md`):** Generates a ranked intelligence brief alongside the structured Apify Dataset and `OUTPUT` JSON report.
- **Zero-PII Compliance by Design:** Explicitly omits `<itunes:owner>`, `<itunes:email>`, `<managingEditor>`, `<webMaster>`, and Atom `<author><email>` nodes; strips HTML and redacts any incidental email addresses or telephone numbers in show and episode descriptions.
- **SSRF & XXE Hardened Networking:** Enforces allowlisted HTTPS on `itunes.apple.com`, validates public-IP DNS resolutions and every HTTP redirect hop on RSS feeds, rejects private/loopback/CGNAT/link-local/IMDS IPs and obfuscated IP literals, enforces memory ceilings, and blocks `<!DOCTYPE`/`<!ENTITY` XML payloads.
- **Exact Micro-USD PPE Ledger:** Supports Apify Pay-Per-Event (PPE) billing with `math.isfinite()` protection for Unlimited platform runs and graceful soft-stopping under finite budget caps.

---

## Pay-Per-Event (PPE) Pricing

| Event Name | Description | Unit Price (USD) |
| --- | --- | ---: |
| `apify-actor-start` | Charged once per Actor run initialization | `$0.005` |
| `itunes-podcast-search` | Charged per Apple iTunes Podcast Search API call | `$0.008` |
| `podcast-rss-parsed` | Charged per public RSS 2.0 / Atom XML feed fetched and parsed | `$0.010` |
| `podcast-intel-emitted` | Charged per deduplicated, scored, Zero-PII podcast record emitted | `$0.003` |

Example run (1 iTunes search + 10 RSS feeds parsed + 10 shows emitted): `$0.005 + $0.008 + 10 × $0.010 + 10 × $0.003 = $0.143`.

---

## Input Configuration

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `query` | string | `"artificial intelligence"` | Primary search query sent to Apple iTunes Podcast Search API. |
| `keywords` | stringList | `[]` | Optional topic keywords matched across show and episode text. |
| `rssUrls` | stringList | `[]` | Optional direct public RSS 2.0 / Atom XML feed URLs to inspect. |
| `country` | string | `"US"` | Two-letter Apple iTunes Storefront ISO country code. |
| `lang` | string | `""` | Optional ISO language prefix filter (e.g., `en`, `es`, `de`). |
| `explicitFilter` | string | `"all"` | Explicit advisory filter (`all`, `clean`, `explicit`). |
| `minEpisodes` | integer | `1` | Minimum total episodes required to retain a show. |
| `onlyActive` | boolean | `false` | Excludes dormant shows outside `activeWithinDays`. |
| `activeWithinDays` | integer | `90` | Maximum days since latest episode for active classification (`1`–`730`). |
| `maxItunesResults` | integer | `15` | Maximum shows retrieved from iTunes Search API (`1`–`100`). |
| `maxFeedsToFetch` | integer | `10` | Maximum RSS/Atom feeds fetched and parsed (`0`–`50`). |
| `maxEpisodesPerFeed` | integer | `5` | Recent episodes extracted per feed (`1`–`25`). |
| `maxOutputItems` | integer | `15` | Maximum ranked podcast records emitted (`1`–`100`). |
| `allowHttpFeeds` | boolean | `true` | Allow public `http://` RSS feeds (with full SSRF DNS/redirect checks). |
| `maxBudgetCents` | integer | `0` | Optional soft budget cap in USD cents (`0` inherits Apify limits). |

---

## Output Artifacts

1. **Dataset (`items`):** Ranked, deduplicated podcast intelligence records containing `priority_score`, `activity_score`, `activity_tier`, `avg_cadence_days`, `episodes_last_30d`, `episodes_last_90d`, `avg_episode_duration_min`, `topic_tags`, `recent_guests`, `recent_episodes`, `feed_url`, and `apple_podcasts_url`.
2. **Key-Value Store `OUTPUT`:** Full JSON execution report with per-source telemetry, deduplication counts, PPE billing breakdown, and ranked podcasts.
3. **Key-Value Store `PODCAST_INTEL_BRIEF.md`:** Structured Markdown intelligence brief with cadence matrix and top-10 show/guest/episode action cards.

---

## Local CLI Usage

No third-party dependencies are required for local CLI or MCP mode (Python 3.9+ standard library only).

```bash
# Search live Apple iTunes + parse RSS feeds (JSON output)
python3 -B -m src.main --query "artificial intelligence" --max-feeds 5 --max-output-items 5

# Emit PODCAST_INTEL_BRIEF.md and JSON report
python3 -B -m src.main \
  --query "venture capital" \
  --keywords "founder,AI,seed" \
  --only-active \
  --max-feeds 8 \
  --format markdown \
  --output-json ./out/podcasts.json \
  --output-md ./out/PODCAST_INTEL_BRIEF.md
```

---

## MCP Server Integration (JSON-RPC 2.0 over stdio)

Start the MCP server directly:

```bash
python3 -B -m src.main --mcp
```

Example MCP client configuration (Claude Desktop / Cursor / Windsurf):

```json
{
  "mcpServers": {
    "podcast-rss-intel": {
      "command": "python3",
      "args": ["-B", "-m", "src.main", "--mcp"],
      "cwd": "/path/to/podcast-rss-intel-mcp"
    }
  }
}
```

### Exposed MCP Tools

- `search_podcasts_and_rss`: Queries Apple iTunes Podcast Search API and parses live RSS 2.0 / Atom XML feeds with activity scoring, summaries, durations, topic tags, and guest mentions.
- `inspect_podcast_rss_feeds`: Directly inspects and scores explicit public podcast RSS 2.0 / Atom URLs.
- `get_podcast_intel_brief`: Generates `PODCAST_INTEL_BRIEF.md` executive Markdown brief.
- `list_intel_sources`: Returns official endpoints, Zero-PII/SSRF/XXE policy, and DevPulse Labs ecosystem links.

### Exposed MCP Resources

- `podcast-intel://sources`: JSON catalog of supported Apple iTunes & RSS/Atom specs.
- `podcast-intel://pricing`: JSON Pay-Per-Event pricing schedule.

---

## Testing

```bash
python3 -B -m unittest discover -s tests -p "test_*.py" -v
```

---

## Upgrade to Production Automation, White-Label Packs & 24×7 Hosted MCP

- **Vertical Toolkit:** [**MCP Production Starter Kit ($29 Solo / $49 Team)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 battle-tested Python stdlib & TypeScript MCP server templates (`stdio` + Streamable HTTP) with XXE/SSRF defense, Zero-PII scrubbing, and PPE budget guards.
- **Full 10-in-1 Engineering, FinOps, GEO & DevSecOps Suite (Save 60%+):** Unlock the [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Enforce OpenAPI diffs, security headers, `llms.txt`, and SSRF checks on every PR with [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate).
- **24×7 Hosted Cloud MCP & Apify Store:** Run zero-config scheduled jobs on [Apify Store (`devpulse_labs/podcast-rss-intel-mcp`)](https://apify.com/devpulse_labs/podcast-rss-intel-mcp) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp`](https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp) · [GitHub Source](https://github.com/allengoldon/podcast-rss-intel-mcp).
