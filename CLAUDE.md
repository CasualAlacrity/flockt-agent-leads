# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

A single-file Python cron agent that scans Reddit (and eventually other platforms) for potential Flockt leads — people asking questions about chicken tracking, seeking tool recommendations, or expressing frustration with manual tracking. It scores posts using the Anthropic API, drafts replies, and sends a prioritized digest email to the founder daily.

## Setup & Running

```bash
# One-time setup
python3 -m venv venv
source venv/bin/activate
pip install praw feedparser anthropic python-dotenv

cp env.example .env
# Edit .env with Reddit API, Anthropic API, and SMTP credentials
```

```bash
# Run manually
source venv/bin/activate
python flockt_leads_agent.py
```

```bash
# Schedule via cron (runs daily at 06:00 UTC)
0 6 * * * /path/to/venv/bin/python /path/to/flockt_leads_agent.py
```

There are no tests, no build step, and no linter configured.

## Architecture

All production logic lives in `flockt_leads_agent.py` (~563 lines). The flow is:

1. **`fetch_reddit_posts()`** — Pulls posts from 11 subreddits via PRAW, applies a keyword pre-filter to reduce API calls
2. **`score_post()`** — Sends each candidate to Anthropic API (claude-sonnet) to score 1–10, classify lead type, and detect spreadsheet/manual-tracking mentions (auto-boosted to 8+)
3. **`draft_reply()`** — Calls Anthropic API to generate a suggested reply for high/medium-scored leads
4. **`generate_feature_signals()`** — Sunday-only: aggregates patterns across the week's leads into a feature signal report
5. **`build_digest()`** — Formats a text email with tier-colored sections (🔴 high, 🟡 medium, ⚪ low) and suggested replies
6. **`send_email()`** — Delivers via SMTP

State is tracked in `flockt_leads.db` (SQLite, auto-created) to avoid re-processing seen posts.

### Key Configuration (hardcoded in the file)

- **Subreddits**: BackYardChickens, chickens, smallfarms, homesteading, selfsufficiency, urbanfarming, frugal, germany, AskEurope, permaculture, beekeeping
- **MAX_AGE_HOURS = 72** — posts older than 3 days are skipped
- **Scoring tiers**: TIER_HIGH=8, TIER_MEDIUM=5
- **Lead types**: pain_point, tool_request, compliance_anxiety, competitor_dissatisfaction, spreadsheet_escape, manual_escape, starting_out, and more

### Reply Generation Rules

Replies must be ≤150 words, friendly/practical tone, and should NOT mention Flockt unless the thread explicitly asks for tool recommendations or it's completely natural. Avoid "solution", "enterprise", "leverage".

## Phased Roadmap

The spec in `flockt_marketing_agent_spec.md` describes 4 phases:

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Reddit (11 subreddits) + reply drafting | **Done** |
| 2 | Forums via feedparser RSS + competitor review scraping | Planned |
| 3 | Facebook/Instagram via Apify scrapers | Planned |
| 4 | Weekly feature signal aggregation (Sunday digest) | Partially implemented |

## Debugging

```bash
# Check what's in the database
sqlite3 flockt_leads.db "SELECT * FROM seen_posts ORDER BY seen_at DESC LIMIT 20;"

# Widen the time window to catch more posts for testing
# Edit MAX_AGE_HOURS = 168  (1 week) temporarily
```

Logs are printed to stdout with `[flockt-leads]` prefix. No log file is written by default.
