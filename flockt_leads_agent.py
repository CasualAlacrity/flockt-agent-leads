#!/usr/bin/env python3
"""
Flockt Marketing Lead Agent — Phase 1 (Reddit)
Scans subreddits for lead opportunities, scores them, drafts replies,
and sends a prioritised digest email.

Cron: 0 6 * * * /path/to/venv/bin/python /path/to/flockt_leads_agent.py

Dependencies:
    pip install anthropic python-dotenv

Environment variables (in .env):
    ANTHROPIC_API_KEY
    SMTP_HOST
    SMTP_PORT                e.g. 587
    SMTP_USER
    SMTP_PASS
    EMAIL_TO                 e.g. seven@flockt.farm
    EMAIL_FROM
"""

import os
import json
import sqlite3
import smtplib
import textwrap
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path

import ssl
import certifi
import anthropic
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────

SUBREDDITS = [
    # Chicken-specific
    "BackYardChickens",
    "chickens",
    "poultry",
    # Small farm / hobby farmer context
    "smallfarms",
    "homesteading",
    "selfsufficiency",
    "urbanfarming",
    # EU/compliance angle
    "germany",
    "AskEurope",
    # "Is it worth it?" crowd
    "frugal",
]

# Posts older than this are skipped
MAX_AGE_HOURS = 72

# Score thresholds
TIER_HIGH = 8
TIER_MEDIUM = 5

# Auto-boost keywords — any post containing these gets a score floor of 8
SPREADSHEET_KEYWORDS = [
    "google sheets", "spreadsheet", "excel", "xlsx", "notebook",
    "paper records", "written down", "notepad", "csv",
]

# Lead type keywords for quick pre-filter (saves API calls)
LEAD_KEYWORDS = [
    # tool / app requests
    "app", "software", "tool", "track", "tracking", "record", "records",
    "manage", "management", "log", "logging",
    # pain points
    "worth it", "profitable", "cost", "profit", "loss", "p&l",
    "break even", "breakeven", "how much",
    # compliance
    "compliance", "regulation", "rules", "inspection", "audit",
    "veterinär", "veterinary", "authority", "permit",
    # breed / production
    "eggs per", "egg production", "laying rate", "breed", "langshan",
    "sussex", "orpington", "performance",
    # health
    "health", "sick", "illness", "treatment", "medication", "vet",
    # spreadsheet escape (also caught by SPREADSHEET_KEYWORDS above)
    "spreadsheet", "excel", "google sheets", "notebook",
    # new / starting out
    "just got", "first hens", "first chickens", "started keeping",
    "new to", "beginner",
]

DB_PATH = Path(os.environ.get("DB_PATH", str(Path(__file__).parent / "flockt_leads.db")))

# ── Database ──────────────────────────────────────────────────────────────────

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seen_posts (
            post_id TEXT PRIMARY KEY,
            platform TEXT,
            seen_at TEXT,
            score INTEGER,
            upvotes INTEGER
        )
    """)
    conn.commit()
    return conn


def is_seen(conn, post_id):
    row = conn.execute(
        "SELECT upvotes FROM seen_posts WHERE post_id = ?", (post_id,)
    ).fetchone()
    return row  # None if not seen, else (upvotes,)


def mark_seen(conn, post_id, platform, score, upvotes):
    conn.execute("""
        INSERT OR REPLACE INTO seen_posts (post_id, platform, seen_at, score, upvotes)
        VALUES (?, ?, ?, ?, ?)
    """, (post_id, platform, datetime.now(timezone.utc).isoformat(), score, upvotes))
    conn.commit()


# ── Reddit ────────────────────────────────────────────────────────────────────

REDDIT_USER_AGENT = "flockt-leads-agent/1.0"


SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def fetch_subreddit_posts(sub_name):
    """Fetch up to 100 new posts from a subreddit via Reddit's public JSON API."""
    url = f"https://www.reddit.com/r/{sub_name}/new.json?limit=100"
    req = urllib.request.Request(url, headers={"User-Agent": REDDIT_USER_AGENT})
    with urllib.request.urlopen(req, timeout=15, context=SSL_CONTEXT) as resp:
        data = json.loads(resp.read())
    return data["data"]["children"]


def fetch_reddit_posts(conn):
    """Return raw candidate posts from all subreddits."""
    candidates = []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)

    for sub_name in SUBREDDITS:
        try:
            print(f"[reddit] Scanning r/{sub_name}...", end=" ", flush=True)
            posts = fetch_subreddit_posts(sub_name)
            before = len(candidates)
            for child in posts:
                post = child["data"]
                created = datetime.fromtimestamp(post["created_utc"], tz=timezone.utc)
                if created < cutoff:
                    continue

                text = f"{post['title']} {post.get('selftext', '')}".lower()

                # Pre-filter: must contain at least one lead keyword
                if not any(kw in text for kw in LEAD_KEYWORDS):
                    continue

                # Re-surface logic: if seen before but upvotes have tripled, re-process
                seen = is_seen(conn, post["id"])
                if seen:
                    prev_upvotes = seen[0] or 1
                    if post["score"] < prev_upvotes * 3:
                        continue  # already seen and not blown up

                candidates.append({
                    "id": post["id"],
                    "platform": "reddit",
                    "subreddit": sub_name,
                    "title": post["title"],
                    "body": post.get("selftext", "")[:1000],
                    "url": f"https://reddit.com{post['permalink']}",
                    "upvotes": post["score"],
                    "comments": post["num_comments"],
                    "age_hours": round((datetime.now(timezone.utc) - created).total_seconds() / 3600, 1),
                    "author": post.get("author", ""),
                })

            found = len(candidates) - before
            print(f"{found} candidates")
            time.sleep(1)  # Be polite — 1 req/sec
        except Exception as e:
            print(f"error: {e}")

    return candidates


# ── AI Scoring & Reply ────────────────────────────────────────────────────────

FLOCKT_CONTEXT = """
Flockt is a free app for hobby farmers and backyard chicken keepers. Website: flockt.farm. App: app.flockt.farm.

Tagline: "Know your flock. Really know it." / "Farm management for the rest of us."
Free to use. Setup takes under 5 minutes. Hosted in Germany, GDPR compliant. Available in EN, DE, FR, IT, ES.

What it does:
- Egg logging: tap to record daily collection from your phone in the coop. Tracks broken eggs, per-flock views, trends.
- Feed tracking: log purchases, weigh bins, get low-stock alerts. Automatically calculates cost per egg and cost per dozen.
- Health tracking: log health cases from first observation to resolution. Tracks medications, withdrawal periods, vet details. Automatically flags eggs as do-not-sell during withdrawal.
- P&L / financials: log egg and bird sales with customer details. Tracks revenue vs feed costs and actual margin. Has a breakeven calculator.
- Compliance records: keeps incoming/outgoing animal registers, vaccination and medication records, and customer contact records — the records EU small-farm regulators ask for. Can generate a lifecycle report. "Compliance-aware, not compliance software."
- Insights: weather-aware production forecasts (explains dips before you worry), breed benchmarks (how your flock compares to expected performance for the breed), cost trends, feed run-out estimates.
- Free planning calculator at flockt.farm/plan — space requirements, cost estimates, break-even analysis. No sign-up needed.

What makes it different:
- Weather-aware: Flockt overlays local weather with your production history to explain and predict dips.
- Breed benchmarks: tells you if your flock is low/typical/good/excellent for your breed, adjusted for weather and season.
- Designed for minimal time in the app — log eggs, weigh feed, note health. Flockt does the rest.
- Compliance records happen naturally as you use it — no extra effort.

Positioning: Talks to people who keep chickens in their back garden, not commercial farmers. Plain, friendly tone. Never salesy.
Compliance framing: Never claim Flockt guarantees regulatory compliance — always say it helps you keep the records.

Lead types to recognise:
- pain_point: expressing frustration with current tracking method
- tool_request: explicitly asking for an app or software recommendation
- compliance_anxiety: worried about regulations, records, inspections
- competitor_dissatisfaction: unhappy with an existing tool
- worth_it_question: asking if chickens are financially worthwhile
- breed_productivity: asking about expected egg production for a breed
- health_logging: asking how to track health events
- spreadsheet_escape: currently using spreadsheets/paper and struggling
- manual_escape: using notebooks or paper records and wanting something better
- starting_out: new keeper asking what to use to track their flock
"""

SCORING_PROMPT = """
You are a lead scoring assistant for Flockt, a farm management app for hobby farmers.

{context}

AUTO-BOOST RULE: If the post mentions Google Sheets, Excel, spreadsheet, notebook, or paper records in the context of farm/flock tracking, the score must be at least 8.

Score this post from 1–10 as a lead for Flockt. Consider:
- How directly does this person's question/problem match what Flockt solves?
- How likely are they to be receptive to a reply mentioning Flockt?
- Recency and engagement (higher upvotes/comments = more reach)

Return ONLY a JSON object with these exact fields:
{{
  "score": <integer 1-10>,
  "lead_type": <one of: pain_point, tool_request, compliance_anxiety, competitor_dissatisfaction, worth_it_question, breed_productivity, health_logging, spreadsheet_escape, manual_escape, starting_out, other>,
  "reason": <one sentence explaining the score>
}}

Post title: {title}
Post body: {body}
Subreddit: r/{subreddit}
Upvotes: {upvotes} | Comments: {comments} | Age: {age_hours}h
"""

REPLY_PROMPT = """
You are helping a solo founder reply to social media posts to grow Flockt, a farm management app for hobby farmers.

{context}

Reply rules:
- Lead with genuine helpfulness. Answer the question first.
- Only mention Flockt directly if the thread is explicitly asking for tool recommendations, OR if a soft mention is very natural.
- If mentioning Flockt: use something like "I've been building something for exactly this — happy to share if you're interested."
- Never claim Flockt guarantees regulatory compliance.
- Match Reddit tone: conversational, helpful, no marketing speak.
- Max 150 words.
- Never use: enterprise, solution, platform, leverage, synergy.
- Write like a real person on Reddit, not an AI. Use normal punctuation — avoid overusing dashes (— or -). Use periods and short sentences instead. No bullet points. No asterisks for emphasis. Just plain flowing text like someone typing a reply on their phone.

Post title: {title}
Post body: {body}
Subreddit: r/{subreddit}
Lead type: {lead_type}

Write only the reply text. No preamble, no explanation.
"""


def score_post(client, post):
    """Score a post and classify its lead type. Returns dict or None on failure."""
    text = f"{post['title']} {post['body']}".lower()

    # Check for spreadsheet auto-boost before API call
    spreadsheet_hit = any(kw in text for kw in SPREADSHEET_KEYWORDS)

    prompt = SCORING_PROMPT.format(
        context=FLOCKT_CONTEXT,
        title=post["title"],
        body=post["body"][:800],
        subreddit=post.get("subreddit", ""),
        upvotes=post["upvotes"],
        comments=post["comments"],
        age_hours=post["age_hours"],
    )

    try:
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        # Strip markdown fences if present
        raw = raw.replace("```json", "").replace("```", "").strip()
        result = json.loads(raw)

        # Apply spreadsheet auto-boost
        if spreadsheet_hit and result["score"] < 8:
            result["score"] = 8
            result["lead_type"] = "spreadsheet_escape"
            result["reason"] += " [auto-boosted: spreadsheet/manual tracking keyword]"

        return result
    except Exception as e:
        print(f"[scoring] Error scoring post {post['id']}: {e}")
        return None


def draft_reply(client, post, lead_type):
    """Generate a suggested reply for a lead post."""
    prompt = REPLY_PROMPT.format(
        context=FLOCKT_CONTEXT,
        title=post["title"],
        body=post["body"][:800],
        subreddit=post.get("subreddit", ""),
        lead_type=lead_type,
    )

    try:
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()
    except Exception as e:
        print(f"[reply] Error drafting reply for {post['id']}: {e}")
        return "(reply generation failed)"


# ── Feature Signal (weekly) ───────────────────────────────────────────────────

FEATURE_SIGNAL_PROMPT = """
You are a product analyst for Flockt, a farm management app for hobby farmers.

{context}

Below are social media posts collected this week that represent potential leads.
Identify recurring themes, unmet needs, or feature gaps that Flockt may not yet address.
Return ONLY a JSON array of up to 6 signal objects:
[
  {{"signal": "brief description of the pattern", "count": <number of posts matching>, "example": "short quote or paraphrase from a post"}}
]

Posts:
{posts}
"""


def generate_feature_signals(client, leads):
    """Run weekly feature gap analysis across collected leads."""
    post_summaries = "\n\n".join(
        f"[{l['lead_type']}] {l['title']}: {l['body'][:200]}"
        for l in leads
    )

    prompt = FEATURE_SIGNAL_PROMPT.format(
        context=FLOCKT_CONTEXT,
        posts=post_summaries[:6000],
    )

    try:
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=800,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        raw = raw.replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except Exception as e:
        print(f"[feature-signal] Error: {e}")
        return []


# ── Digest Email ──────────────────────────────────────────────────────────────

TIER_EMOJI = {
    "high": "🔴",
    "medium": "🟡",
    "low": "⚪",
}

LEAD_TYPE_LABELS = {
    "pain_point": "Pain point",
    "tool_request": "Tool request",
    "compliance_anxiety": "Compliance anxiety",
    "competitor_dissatisfaction": "Competitor dissatisfaction",
    "worth_it_question": "\"Worth it?\" question",
    "breed_productivity": "Breed productivity",
    "health_logging": "Health logging",
    "spreadsheet_escape": "Spreadsheet escape 📊",
    "manual_escape": "Manual/paper escape",
    "starting_out": "New keeper — starting out",
    "other": "Other",
}


def build_digest(high, medium, low_count, feature_signals, run_date):
    total = len(high) + len(medium) + low_count
    channels = "Reddit"  # extend as phases grow

    lines = [
        "=" * 60,
        f"  FLOCKT LEAD DIGEST",
        f"  {run_date.strftime('%A, %d %B %Y')}",
        f"  {total} leads found across {channels}",
        "=" * 60,
        "",
    ]

    def format_lead(i, lead, tier):
        emoji = TIER_EMOJI[tier]
        ltype = LEAD_TYPE_LABELS.get(lead["lead_type"], lead["lead_type"])
        block = [
            f"{emoji} [{i}] r/{lead['subreddit']} · {lead['age_hours']}h ago · Score: {lead['score']}/10",
            f"    Type: {ltype}",
            f"    Reason: {lead['reason']}",
            f"    Post: \"{lead['title']}\"",
        ]
        if lead["body"].strip():
            preview = textwrap.shorten(lead["body"], width=120, placeholder="...")
            block.append(f"    Body: {preview}")
        block += [
            f"    URL: {lead['url']}",
            f"    Engagement: {lead['comments']} comments · {lead['upvotes']} upvotes",
        ]
        if lead.get("draft_reply"):
            block += [
                "",
                "    💬 Suggested reply (copy-paste ready):",
                "    " + "-" * 56,
                lead["draft_reply"],
                "    " + "-" * 56,
            ]
        block.append("")
        return block

    # High priority
    if high:
        lines.append(f"🔴 HIGH PRIORITY ({len(high)})")
        lines.append("─" * 60)
        for i, lead in enumerate(high, 1):
            lines.extend(format_lead(i, lead, "high"))
    else:
        lines += ["🔴 HIGH PRIORITY — none this run", ""]

    # Medium priority
    if medium:
        lines.append(f"🟡 MEDIUM PRIORITY ({len(medium)})")
        lines.append("─" * 60)
        for i, lead in enumerate(medium, 1):
            lines.extend(format_lead(i, lead, "medium"))
    else:
        lines += ["🟡 MEDIUM PRIORITY — none this run", ""]

    # Low / skipped
    lines += [
        f"⚪ LOW / SKIPPED: {low_count} leads below threshold (score < {TIER_MEDIUM})",
        "",
    ]

    # Feature signals (Sundays only)
    if feature_signals:
        lines += [
            "=" * 60,
            "📊 FEATURE SIGNALS THIS WEEK",
            "─" * 60,
        ]
        for sig in feature_signals:
            lines.append(f"  · {sig['signal']} ({sig.get('count', '?')} posts)")
            if sig.get("example"):
                lines.append(f"    e.g. \"{sig['example']}\"")
        lines.append("")

    lines += [
        "─" * 60,
        f"Generated by flockt_leads_agent.py · {run_date.isoformat()}",
    ]

    return "\n".join(lines)


def send_email(subject, body):
    msg = MIMEMultipart()
    msg["From"] = os.environ["EMAIL_FROM"]
    msg["To"] = os.environ["EMAIL_TO"]
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", 587))) as server:
        server.starttls()
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        server.send_message(msg)

    print(f"[email] Digest sent to {os.environ['EMAIL_TO']}")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    run_date = datetime.now(timezone.utc)
    print(f"[flockt-leads] Starting run at {run_date.isoformat()}")

    conn = init_db()
    ai = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    # 1. Fetch candidates
    print("[flockt-leads] Fetching Reddit posts...")
    candidates = fetch_reddit_posts(conn)
    print(f"[flockt-leads] {len(candidates)} candidates after keyword pre-filter")

    # 2. Score each candidate
    high, medium, low_count = [], [], 0
    all_scored = []

    for i, post in enumerate(candidates, 1):
        print(f"[scoring] {i}/{len(candidates)} r/{post['subreddit']}: \"{post['title'][:60]}\"")
        result = score_post(ai, post)
        if result is None:
            continue

        post["score"] = result["score"]
        post["lead_type"] = result["lead_type"]
        post["reason"] = result["reason"]
        print(f"          → score {post['score']}/10  [{post['lead_type']}]  {post['reason']}")

        mark_seen(conn, post["id"], "reddit", post["score"], post["upvotes"])

        if post["score"] >= TIER_HIGH:
            print(f"          → 🔴 HIGH — drafting reply...")
            post["draft_reply"] = draft_reply(ai, post, post["lead_type"])
            high.append(post)
            all_scored.append(post)
        elif post["score"] >= TIER_MEDIUM:
            print(f"          → 🟡 MEDIUM — drafting reply...")
            post["draft_reply"] = draft_reply(ai, post, post["lead_type"])
            medium.append(post)
            all_scored.append(post)
        else:
            low_count += 1

    # Sort by score descending
    high.sort(key=lambda x: x["score"], reverse=True)
    medium.sort(key=lambda x: x["score"], reverse=True)

    print(f"[flockt-leads] High: {len(high)}, Medium: {len(medium)}, Low/skipped: {low_count}")

    # 3. Feature signals on Sundays
    feature_signals = []
    if run_date.weekday() == 6 and all_scored:  # 6 = Sunday
        print("[flockt-leads] Sunday — generating feature signals...")
        feature_signals = generate_feature_signals(ai, all_scored)

    # 4. Build and send digest
    total_actionable = len(high) + len(medium)
    if total_actionable == 0 and not feature_signals:
        print("[flockt-leads] No actionable leads. Skipping email.")
        conn.close()
        return

    subject = (
        f"Flockt Lead Digest — {total_actionable} leads · "
        f"{run_date.strftime('%d %b %Y')}"
    )
    body = build_digest(high, medium, low_count, feature_signals, run_date)

    print("[flockt-leads] Sending digest...")
    send_email(subject, body)

    conn.close()
    print("[flockt-leads] Done.")


if __name__ == "__main__":
    main()
