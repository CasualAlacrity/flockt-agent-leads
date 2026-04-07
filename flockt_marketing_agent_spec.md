# Flockt Marketing Agent — Specification
*Version 1.0 — April 2026*

---

## 1. Purpose

The Flockt Marketing Agent is a cron-runnable Python script (consistent with the existing Reddit monitor) that scans social media, forums, and review platforms for lead opportunities — people asking questions or expressing frustrations that Flockt directly addresses. It produces a daily or weekly digest email with prioritised leads and AI-drafted reply suggestions for manual review before posting.

The agent does **not** post autonomously. It assists the founder in identifying and responding to the right conversations at the right time, in keeping with Flockt's community-first positioning ("participate genuinely before promoting").

---

## 2. Lead Definition

A **lead** is any public post or comment that represents an acquisition opportunity. This includes:

| Type | Examples |
|---|---|
| **Pain point** | "I can't find a simple app to track my chicken eggs" |
| **Tool request** | "Does anyone use software to track their flock?" |
| **Compliance anxiety** | "What records do I need to keep for my backyard hens in Germany?" |
| **Competitor dissatisfaction** | "I tried [X] but it's way too complicated for a small flock" |
| **"Is it worth it?" question** | "Are backyard chickens actually cost effective?" |
| **Breed productivity question** | "How many eggs should I expect from my Langshans?" |
| **Health logging question** | "How do you keep track of chicken health issues?" |
| **Flock P&L curiosity** | "Has anyone actually calculated how much their eggs cost per dozen?" |
| **Spreadsheet escape** | "I've been tracking eggs in Google Sheets but it's getting messy", "Does anyone have a good spreadsheet template for this?", "My Excel setup is getting out of hand" |
| **Manual/paper escape** | "I keep a notebook but I can never find anything", "I've been writing it down but I need something better" |
| **Overwhelm / starting out** | "Just got my first hens — what do you use to keep track of everything?" |

Leads are **not**:
- Purely commercial/enterprise poultry discussions
- Spam or bot content
- Posts older than 30 days (unless resurface logic applies)

---

## 3. Channels

### 3.1 Reddit
Extend the existing monitor. Add subreddits:

**Primary (high intent):**
- r/BackYardChickens
- r/chickens
- r/smallfarms
- r/homesteading

**Secondary (broader reach):**
- r/selfsufficiency
- r/urbanfarming
- r/permaculture
- r/frugal *("are chickens worth it?" discussions surface here)*
- r/germany, r/AskEurope *(compliance/regulations angle)*
- r/beekeeping *(crossover hobby farmer audience)*

**Monitoring method:** feedparser (existing) + PRAW for comment-level scanning if needed.

### 3.2 Facebook Groups
Public groups only (no auth required for public content via scraping or third-party APIs).

**Target groups:**
- Backyard Chickens (Facebook Group, ~500k members)
- Small Farm Nation
- Hobby Farming Community
- Keeping Chickens (UK/EU groups)
- German-language groups: "Hühner halten", "Hobby Landwirtschaft Deutschland"

**Monitoring method:** Apify Facebook Groups Scraper (free tier covers ~100 posts/day) or similar. Store last-seen post IDs to avoid duplicates.

### 3.3 Instagram
Hashtag monitoring for lead discovery (not reply — Instagram replies work best as DMs or comments on public posts).

**Target hashtags:**
- #backyardchickens, #chickensofinstagram, #hobbyfarm, #smallfarm
- #hühnerhaltung, #kleinesfarm, #geflügelhaltung *(German-language)*
- #freerangechickens, #eggsofinstagram

**Monitoring method:** Apify Instagram Hashtag Scraper or Instaloader (respect rate limits). Flag posts with explicit questions (contains "?", or keywords like "app", "track", "record", "worth it").

### 3.4 Competitor & Review Monitoring
Track mentions of known alternatives to catch dissatisfied users.

**Competitors to monitor:**
- FarmHack / Farmbrite / Tend (general farm management)
- Chicktrack, Eggcellent (niche poultry apps)
- "Excel spreadsheet" as a proxy for unsophisticated tracking

**Review platforms:**
- Google Play / App Store reviews for competitor apps (use AppFollow free tier or manual scraping)
- Capterra / GetApp / G2 for any small farm software reviews
- Trustpilot (lower priority)

**Monitoring method:** web_search + web_fetch via Anthropic API call, or targeted Apify scrapers per platform.

### 3.5 Bonus: Forum & Community Platforms
- The Poultry Site forums
- BackYardChickens.com forum (separate from subreddit)
- Homesteading Today forums
- German-language: Hü, Geflügelforum

**Monitoring method:** feedparser (most have RSS) or Apify.

---

## 4. Scoring & Prioritisation

Each lead is scored 1–10 by the Anthropic API call. Scoring criteria:

| Factor | Weight | Notes |
|---|---|---|
| **Intent clarity** | High | Explicit tool request > implicit frustration |
| **Pain point match** | High | Maps to a Flockt feature or differentiator |
| **Engagement** | Medium | Comments/upvotes signal active conversation worth joining |
| **Recency** | Medium | <24h = prime window; <72h = still viable; >1 week = low priority |
| **Geography** | Medium | EU/German signals = strongest fit for compliance angle |
| **Reach** | Low | Large subreddit/group = more eyes on a reply |
| **Spreadsheet/manual signal** | Auto-boost | Any mention of Google Sheets, Excel, spreadsheet, notebook, or paper records → floor score of 8 regardless of other factors |

**Priority tiers:**

| Tier | Score | Action |
|---|---|---|
| 🔴 High | 8–10 | Always included; drafted reply required |
| 🟡 Medium | 5–7 | Included in digest; drafted reply optional |
| ⚪ Low | 1–4 | Omitted from digest unless slow week |

---

## 5. Draft Reply Generation

For High and Medium leads, the agent generates a suggested reply using the Anthropic API. The reply must:

- **Not mention Flockt by name unless the thread is explicitly asking for tool recommendations.** Lead with helpfulness; mention Flockt only if natural.
- Follow Flockt's tone: friendly, practical, plain language, no enterprise jargon.
- Be appropriately length-matched to the platform (Reddit = paragraph OK; Instagram comment = 1–2 sentences).
- Include a soft CTA if appropriate: "I've been building something for exactly this — happy to share if you're interested."
- Never claim compliance guarantees.

**System prompt template (for reply generation call):**

```
You are helping a solo founder reply to social media posts on behalf of Flockt, a farm management app for hobby farmers.

Flockt's tone: friendly, practical, plain language. Not enterprise. Not salesy. Talks to people who keep chickens in their back garden.

Key differentiators: compliance-aware record-keeping (EU/Germany focus), simple flock P&L, breed benchmarking, health case tracking, audit-ready lifecycle reports.

Compliance framing: Flockt is "compliance-aware, not compliance software." Never claim it guarantees regulatory compliance.

Reply rules:
- Lead with genuine helpfulness. Answer the question first.
- Only mention Flockt if the thread is asking for tool recommendations, OR if a soft mention is very natural.
- If mentioning Flockt: "I've been building something for exactly this — happy to share if you're interested."
- Match platform tone: Reddit = conversational paragraph; Facebook = warm and direct; Instagram = brief.
- Never use: enterprise, solution, platform, leverage, synergy.
- Max length: 150 words unless thread context demands more.

Post: {post_content}
Platform: {platform}
Lead type: {lead_type}

Write a reply. Do not include preamble or explanation — just the reply text.
```

---

## 6. Digest Email Format

Delivered daily (or weekly on slow weeks — auto-detect based on lead count threshold of ~5).

**Subject line:** `Flockt Lead Digest — {N} leads found ({date})`

**Structure:**

```
--- FLOCKT LEAD DIGEST ---
{date} | {N} leads found across {channels}

🔴 HIGH PRIORITY ({n})
──────────────────────────────
[1] r/BackYardChickens • 4h ago • Score: 9/10
Type: Tool request
Post: "Does anyone use an app to track egg production and feed costs?..."
URL: https://reddit.com/...
Engagement: 12 comments, 45 upvotes

Suggested reply:
"Feed tracking alongside egg production is something a lot of people cobble together in spreadsheets — I've been building an app that does both in one place. It also gives you a simple P&L so you can see if your flock is actually breaking even. Happy to share if you're curious."

──────────────────────────────

🟡 MEDIUM PRIORITY ({n})
[...]

──────────────────────────────
⚪ LOW / SKIPPED THIS WEEK: {n} leads below threshold
Full log: /path/to/leads_{date}.json
```

---

## 7. Deduplication & State

- Maintain a `seen_ids.json` (or SQLite table) of all post/comment IDs already processed.
- Re-surface a lead if it gains significant new engagement (e.g., upvotes 3× since last seen) — useful for Reddit threads that blow up.
- Competitor review leads are re-checked weekly regardless.

---

## 8. Feature Gap Detection (Light Research Mode)

Once per week (Sunday digest), the agent runs an additional pass:

- Collects the last 7 days of leads
- Groups by lead type / pain point
- Asks the Anthropic API: *"Based on these conversations, what features or pain points are users expressing that Flockt may not yet address?"*
- Appends a **Feature Signal** section to the Sunday digest:

```
📊 FEATURE SIGNALS THIS WEEK
Based on 34 leads collected:
- 8 mentions of wanting to track medication/treatment history alongside health events
- 5 mentions of wanting multi-flock comparison in one view
- 3 mentions of wanting a mobile-first entry flow for egg logging
```

This keeps product and marketing feedback loops connected without requiring a separate workflow.

---

## 9. Tech Stack

| Component | Choice | Notes |
|---|---|---|
| Language | Python 3.x | Consistent with existing monitor |
| Scheduler | cron | Daily at 06:00 local time |
| Reddit | feedparser + PRAW | Extend existing |
| Facebook/Instagram | Apify scrapers | Free tier sufficient for beta stage |
| Forums | feedparser (RSS) | Most forum platforms support RSS |
| Competitor reviews | web_fetch + Anthropic API | Weekly cadence |
| AI scoring/replies | Anthropic API (claude-sonnet-4) | Reuse existing API key |
| State | SQLite (leads.db) | Simple, no infrastructure overhead |
| Email delivery | SMTP / SendGrid free tier | Consistent with existing digest |
| Config | .env file | API keys, subreddit list, email target |

---

## 10. Configuration File (leads_agent_config.yaml)

```yaml
schedule:
  daily_run: "06:00"
  feature_signal_day: "Sunday"
  low_volume_threshold: 5  # switch to weekly digest if fewer leads than this

channels:
  reddit:
    enabled: true
    subreddits:
      - BackYardChickens
      - chickens
      - smallfarms
      - homesteading
      - selfsufficiency
      - urbanfarming
      - frugal
      - germany
  facebook:
    enabled: true
    apify_token: ${APIFY_TOKEN}
  instagram:
    enabled: true
    hashtags:
      - backyardchickens
      - hobbyfarm
      - hühnerhaltung
  competitors:
    enabled: true
    names:
      - Farmbrite
      - Tend
      - Chicktrack
      - Eggcellent
  forums:
    enabled: true

scoring:
  high_threshold: 8
  medium_threshold: 5

reply_generation:
  enabled: true
  tiers: ["high", "medium"]

email:
  to: seven@flockt.farm
  subject_prefix: "Flockt Lead Digest"
```

---

## 11. Build Phases

**Phase 1 — Reddit extension (1–2 days)**
Extend existing monitor with improved scoring, reply drafting, and comment-level PRAW scanning.

**Phase 2 — Forum + competitor monitoring (2–3 days)**
Add feedparser forum sources and weekly competitor review scrape via web_fetch.

**Phase 3 — Facebook + Instagram (3–5 days)**
Integrate Apify scrapers, add deduplication, test digest formatting.

**Phase 4 — Feature signal weekly pass (1 day)**
Add Sunday aggregation prompt and append to digest.

---

*This agent is designed to scale with Flockt's growth. All channels can be toggled in config. No channel posts autonomously — all replies are drafted for manual review before use.*
