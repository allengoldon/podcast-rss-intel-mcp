# Podcast RSS & Apple iTunes Show & Guest Intelligence Radar MCP

**Discover podcasts via the official Apple iTunes Search API and parse public RSS 2.0 / Atom 1.0 XML feeds for release cadence scoring, episode summaries, durations, topic tags, and Zero-PII public guest mentions — zero scraping, zero API keys.**

| ☁️ Try Hosted Cloud MCP (24×7) | ⚡ Run Zero-Install via `uvx` | 📄 White-Label Preview & Starter Kit |
| --- | --- | --- |
| [**Launch on Apify Cloud MCP →**](https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp)<br>[Apify Store (`devpulse_labs`)](https://apify.com/devpulse_labs/podcast-rss-intel-mcp) | [**Copy `.vscode/mcp.json` & `uvx` →**](#quick-start-zero-install-uvx--ide-mcp-setup)<br>[GitHub Source](https://github.com/allengoldon/podcast-rss-intel-mcp) | [**Preview White-Label Agency PDF (`Cmd/Ctrl+P`) →**](https://allengoldon.github.io/previews/ai-geo-agency-audit-report.html)<br>[**Buy MCP Starter Kit ($29/$49)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) · [**All-Access ($99/$149)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |

> **Free Browser Sandboxes, Playbook & CI Gate:** [**Free MCP Client Sandbox Tester**](https://allengoldon.github.io/mcp-client-sandbox-tester/) · [**Free MCP Config Studio**](https://allengoldon.github.io/mcp-config-studio/) · [**MCP Server SSRF & DNS-Pinning Production Guide**](https://allengoldon.github.io/guides/mcp-server-ssrf-dns-pinning-production-guide.html) · [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate)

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

## Quick Start: Zero-Install `uvx` & IDE MCP Setup

No third-party dependencies required for local CLI or MCP mode (Python 3.9+ standard library only).

### 1. Run Immediately via `uvx` (Zero Clone)

```bash
# Search Apple iTunes podcasts + parse live RSS feeds via uvx
uvx --from git+https://github.com/allengoldon/podcast-rss-intel-mcp \
  podcast-rss-intel-mcp \
  --query "artificial intelligence" \
  --only-active \
  --max-feeds 5 \
  --format markdown

# Local CLI run exporting JSON + PODCAST_INTEL_BRIEF.md
python3 -B -m src.main \
  --query "venture capital" \
  --keywords "founder,AI,seed" \
  --only-active \
  --max-feeds 8 \
  --format markdown \
  --output-json ./out/podcasts.json \
  --output-md ./out/PODCAST_INTEL_BRIEF.md
```

### 2. VS Code (`.vscode/mcp.json`)

```json
{
  "servers": {
    "podcast-rss-intel": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/podcast-rss-intel-mcp",
        "podcast-rss-intel-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 3. Claude Desktop / Cursor / Windsurf (`mcp.json`)

```json
{
  "mcpServers": {
    "podcast-rss-intel": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/podcast-rss-intel-mcp",
        "podcast-rss-intel-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 4. Hosted Cloud MCP (24×7 Zero-Maintenance)

- **One-Click Cloud MCP:** [`https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp`](https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp)
- **Apify Store Actor:** [`https://apify.com/devpulse_labs/podcast-rss-intel-mcp`](https://apify.com/devpulse_labs/podcast-rss-intel-mcp)

---

## Free CLI/MCP vs. Commercial Production Kits ($29–$49 / $99–$149 Bundle)

| Capability | Free Open-Source CLI & MCP (MIT) | [MCP Production Starter Kit ($29 Starter / $49 Pro)](https://havsoul.gumroad.com/l/mcp-production-starter-kit) | [DevPulse All-Access Bundle ($99 Solo / $149 Team)](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |
| --- | :---: | :---: | :---: |
| Live Apple iTunes Search + RSS 2.0/Atom cadence & guest JSON + MD | ✅ | ✅ | ✅ |
| `uvx` Stdio MCP Server + Apify Cloud MCP integration | ✅ | ✅ | ✅ |
| **5 Hardened Python & TypeScript MCP Server Templates (XXE/SSRF + PPE Guards)** | — | ✅ | ✅ |
| **White-label Print/PDF Audit Templates + GEO/SEO & OpsGuard Packs** ([Live Preview](https://allengoldon.github.io/previews/ai-geo-agency-audit-report.html)) | — | — | ✅ |
| **All 10+ Engineering, GEO/SEO, DevSecOps, FinOps & MCP Starter Kits (Save 60%+)** | — | — | ✅ |
| **Pricing Model** | Free (MIT) / Pay-Per-Event on Apify | **One-time purchase (Commercial source license)** | **One-time purchase (All future v1.x updates)** |

---

## Key Capabilities

- **100% Official Public Endpoints (Zero API Keys, Zero Scraping):** Queries `https://itunes.apple.com/search?media=podcast&entity=podcast` and parses syndicated RSS 2.0 / Atom 1.0 XML channels (`itunes:*`, `content:encoded`, `dc:creator`).
- **Cadence, Velocity & Guest Intelligence:** Computes average release cadence, 30d/90d velocity, average duration, activity tier (`daily_active` through `dormant`), topic tags, and public episode guest attributions.
- **Zero-PII, XXE & SSRF Hardening:** Explicitly omits `<itunes:owner>`, `<itunes:email>`, `<managingEditor>`, `<webMaster>`, and Atom `<author><email>`; blocks `<!DOCTYPE`/`<!ENTITY` XML payloads; validates public DNS and every redirect hop against private/loopback/CGNAT/link-local/IMDS IPs.

---

## Pay-Per-Event (PPE) Pricing & Input Configuration

| Event Name | Description | Unit Price (USD) |
| --- | --- | ---: |
| `apify-actor-start` | Charged once per Actor run initialization | `$0.005` |
| `itunes-podcast-search` | Charged per Apple iTunes Podcast Search API call | `$0.008` |
| `podcast-rss-parsed` | Charged per public RSS 2.0 / Atom XML feed fetched and parsed | `$0.010` |
| `podcast-intel-emitted` | Charged per deduplicated, scored, Zero-PII podcast record emitted | `$0.003` |

Example run (1 iTunes search + 10 RSS feeds + 10 shows emitted): `$0.005 + $0.008 + 10 × $0.010 + 10 × $0.003 = $0.143`.

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `query` / `keywords` | string / stringList | `"artificial intelligence"` / `[]` | iTunes search query and topic keywords. |
| `rssUrls` / `country` / `lang` | stringList / string | `[]` / `"US"` / `""` | Direct public RSS/Atom URLs, storefront country, and ISO language. |
| `onlyActive` / `activeWithinDays` | boolean / integer | `false` / `90` | Filter out dormant shows outside active recency window. |
| `maxFeedsToFetch` / `maxOutputItems` | integer | `10` / `15` | Max RSS feeds fetched (`0–50`) and ranked shows emitted (`1–100`). |
| `allowHttpFeeds` / `maxBudgetCents` | boolean / integer | `true` / `0` | Allow public HTTP feeds (SSRF-checked) and optional soft budget cap. |

### Exposed MCP Tools & Resources

- **Tools:** `search_podcasts_and_rss`, `inspect_podcast_rss_feeds`, `get_podcast_intel_brief`, `list_intel_sources`
- **Resources:** `podcast-intel://sources`, `podcast-intel://pricing`
- **Output Artifacts:** Apify Dataset (`items`), Key-Value Store `OUTPUT`, Key-Value Store `PODCAST_INTEL_BRIEF.md`.

---

## Testing

```bash
python3 -B -m unittest discover -s tests -p "test_*.py" -v
```

---

## Upgrade to Production Automation, White-Label Packs & 24×7 Hosted MCP

- **Vertical Toolkit:** [**MCP Production Starter Kit ($29 Starter / $49 Pro)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 battle-tested Python stdlib & TypeScript MCP server templates (`stdio` + Streamable HTTP) with XXE/SSRF defense, Zero-PII scrubbing, and PPE budget guards ([**White-Label PDF Preview**](https://allengoldon.github.io/previews/ai-geo-agency-audit-report.html) — `Cmd/Ctrl+P`).
- **Full 10-in-1 Engineering, FinOps, GEO & DevSecOps Suite (Save 60%+):** Unlock [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Install [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate) ([Source](https://github.com/allengoldon/devpulse-ai-ready-pr-gate)).
- **24×7 Hosted Cloud MCP & Apify Store:** Run zero-config scheduled jobs on [Apify Store (`devpulse_labs/podcast-rss-intel-mcp`)](https://apify.com/devpulse_labs/podcast-rss-intel-mcp) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp`](https://mcp.apify.com/?actors=devpulse_labs/podcast-rss-intel-mcp) · [GitHub Source](https://github.com/allengoldon/podcast-rss-intel-mcp).
