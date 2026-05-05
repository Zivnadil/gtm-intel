"""
GTM Social Intelligence Agent
Runs daily at 7am IST. Enforces 3 Reddit + 2 Twitter posts in every report,
then generates 4 full Reddit drafts (2 per subreddit) and sends them to Slack
as threaded options. pending_posts.json is written locally and uploaded to S3
so the Lambda approval bot can pick them up.

Reddit strategy: search week-wide across 6 subreddits, filter to last 72h,
rank by composite score. Wider window avoids the "nothing today" problem
while keeping content fresh.
Twitter strategy: strict GTM filter, engagement threshold ≥ 10 total.
"""

import os
import sys
import json
import subprocess
import boto3
from datetime import datetime, timezone

SLACK_CHANNEL = "D04SAVD3CDC"

# Subreddits ranked by GTM signal quality
REDDIT_SUBREDDITS = [
    "coldemail",
    "sales",
    "startups",
    "SaaS",
    "marketing",
    "entrepreneur",
    "leadgeneration",
    "Emailmarketing",
]

REDDIT_QUERIES = [
    'AI "sales automation" OR "lead enrichment" OR "AI SDR" OR "outbound agent"',
    '"GTM" AI automation workflow prospecting pipeline',
    'AI "cold email" OR "data enrichment" OR "sales agent" OR "vibe prospecting"',
    '"AI prospecting" OR "AI outbound" OR "GTM engineer" OR "sales intelligence"',
]

TWITTER_QUERIES = [
    '"Claude code" GTM',
    '"AI SDR" OR "AI outbound" OR "GTM agent" OR "vibe prospecting"',
    '"GTM engineering" AI',
    '"data enrichment" AI agents sales',
    'AI "sales automation" OR "marketing automation" pipeline prospecting',
]

# Minimum thresholds — posts below these are noise
REDDIT_MIN_SCORE = 5
REDDIT_MIN_COMMENTS = 5
TWITTER_MIN_ENGAGEMENT = 10  # likes + retweets + quotes

# How many days back to look for Reddit (wider window = more candidates)
REDDIT_LOOKBACK_DAYS = 3

# Draft subreddits for approval workflow
DRAFT_SUBREDDITS = ["ExploriumAI", "VibeProspectingAI"]


PROMPT_TEMPLATE = """You are a social intelligence agent for AgentSource — a unified B2B data API that replaces fragmented vendors (Apollo, PDL, ZoomInfo, Clay) with one API for AI-powered GTM workflows.

Today's date: {today}

## YOUR TASK

Search social media for posts about AI specifically applied to go-to-market (GTM), sales automation, and marketing technology.

A post is only relevant if AI is directly connected to a GTM/sales/marketing use case.
DISCARD: generic AI news, crypto, energy, sports, non-English, spam, politics.

## MANDATORY OUTPUT FORMAT

You MUST deliver exactly:
- **3 Reddit posts** (from the last {lookback_days} days)
- **2 Twitter/X posts** (from the last 24 hours)

This ratio is non-negotiable. If the last 24h on Reddit is thin, extend to {lookback_days} days.
If a subreddit has nothing relevant, try the next one. Never substitute extra Twitter for missing Reddit.

## STEP 1 — REDDIT SEARCH (find 3 posts)

Search these subreddits in order until you have 3 qualifying posts:
{subreddits}

Use these queries across subreddits:
{reddit_queries}

Parameters:
- sort: top, time: week (gives more candidates than "day")
- Require: score ≥ {min_score} AND (comments ≥ {min_comments} OR score ≥ 20)
- Keep only posts where AI is the mechanism AND domain is GTM/sales/marketing
- Fields: id, title, selftext, authorUsername, subredditName, createdAtDate, score, commentsCount, permalink

Rank survivors by: (score × 2) + commentsCount. Pick top 3.

## STEP 2 — TWITTER SEARCH (find 2 posts)

Search last 24 hours only. Filter out retweets. English only.
Use these queries:
{twitter_queries}

Parameters:
- Fields: id, text, authorUsername, createdAtDate, likeCount, retweetCount, quoteCount, impressionCount
- Keep only posts with total engagement (likes + retweets + quotes) ≥ {min_twitter_engagement}
- Keep only posts where AI is the mechanism AND domain is GTM/sales/marketing

Rank by total engagement. Pick top 2.

## STEP 3 — TOP 3 TRENDS

From all collected posts, identify 3 significant trends.
Significance = popularity + engagement + GTM relevance combined.
For each trend: one sentence naming it + one sentence on why it matters for AI in GTM today.

## STEP 4 — READ STRATEGY CONTEXT

Search for any available context about Explorium, AgentSource, or Vibe Prospecting strategy.
Also fetch r/VibeProspectingAI and r/ExploriumAI recent posts (last 30 days) to build a do-not-repeat list.
Also fetch hot topics from r/coldemail, r/sales, r/startups, r/SaaS (sort: top, time: week) to know what angles are already saturated.

## STEP 5 — 4 REDDIT DRAFTS (2 per subreddit)

Write 2 full drafts for r/ExploriumAI and 2 full drafts for r/VibeProspectingAI.
Each draft must be complete and ready to post — title + body, no placeholders.

### Draft quality rules (non-negotiable):
1. Lead with a real problem or observation from the practitioner's perspective — NOT a product pitch.
2. Storytelling structure: hook → context → conflict → resolution/insight.
3. Include specific numbers or outcomes where possible ("Cut research time from 4 hours to 20 minutes").
4. End with a genuine question or invite to drive comments.
5. Title must NOT lead with a brand name — lead with the problem or concept.
6. Body length: 150–400 words.
7. No topic or angle already covered in r/VibeProspectingAI or r/ExploriumAI in the last 30 days (your do-not-repeat list from Step 4).
8. Each of the 4 drafts must be a clearly different angle (different problem, audience, or format).
9. Ideas must ride conversations trending right now from Steps 1–2, not last week's.

### r/ExploriumAI angle: technical/API-focused — data quality, replacing fragmented vendors, unified B2B data layer.
### r/VibeProspectingAI angle: practitioner workflow — "how I set this up", day-in-the-life of AI-native GTM rep.

Format each draft exactly like this:
---DRAFT START---
Subreddit: ExploriumAI
Title: [title ≤300 chars]
Body:
[full post body, 150–400 words]
---DRAFT END---

## STEP 6 — SEND TO SLACK channel {slack_channel}

Send ONE message with exactly this structure (no more, no less):

```
🧠 AI x GTM Social Intelligence Report — {today}

📌 TOP 3 TRENDS
[3 trends]

🔗 TOP 5 POSTS (3 Reddit · 2 Twitter)
[5 posts with @handle or u/handle, one-line insight, engagement, link]

💡 TODAY'S REDDIT DRAFTS
4 drafts being sent separately for approval.
```

Post links format:
- Twitter: https://x.com/{{username}}/status/{{id}}
- Reddit: https://reddit.com{{permalink}}

## STEP 7 — SEND DRAFT OPTIONS TO SLACK + WRITE pending_posts.json

Send exactly 2 Slack messages to channel {slack_channel} (one per subreddit).

Each message format:
```
📝 *r/[Subreddit]* — Edit your preferred option, then @mention me with your final version.

Title: and Body: must be clearly labeled in your reply so I can parse and post it.

*Option A*
Title: [title]

Body:
[body]

---

*Option B*
Title: [title]

Body:
[body]
```

After BOTH messages are sent, capture the `ts` field from each Slack response and write a file called `pending_posts.json` to disk (use the Write file tool) with this exact structure:
```json
[
  {{"subreddit": "ExploriumAI", "channel": "{slack_channel}", "thread_ts": "<ts from ExploriumAI message>", "status": "pending"}},
  {{"subreddit": "VibeProspectingAI", "channel": "{slack_channel}", "thread_ts": "<ts from VibeProspectingAI message>", "status": "pending"}}
]
```

IMPORTANT: Write the file to `./pending_posts.json` — this exact relative path. The orchestrator will upload it to S3 after you finish.
"""


def build_prompt():
    today = datetime.now(timezone.utc).strftime("%B %d, %Y")
    return PROMPT_TEMPLATE.format(
        today=today,
        lookback_days=REDDIT_LOOKBACK_DAYS,
        subreddits="\n".join(f"  - r/{s}" for s in REDDIT_SUBREDDITS),
        reddit_queries="\n".join(f'  - {q}' for q in REDDIT_QUERIES),
        twitter_queries="\n".join(f'  - {q}' for q in TWITTER_QUERIES),
        min_score=REDDIT_MIN_SCORE,
        min_comments=REDDIT_MIN_COMMENTS,
        min_twitter_engagement=TWITTER_MIN_ENGAGEMENT,
        slack_channel=SLACK_CHANNEL,
    )


def upload_pending_posts_to_s3():
    bucket = os.environ.get("S3_BUCKET_NAME")
    if not bucket:
        print("WARNING: S3_BUCKET_NAME not set — skipping S3 upload of pending_posts.json")
        return
    if not os.path.exists("pending_posts.json"):
        print("No pending_posts.json written by agent — skipping S3 upload")
        return
    boto3.client("s3").upload_file("pending_posts.json", bucket, "pending_posts.json")
    print(f"[{datetime.now().isoformat()}] Uploaded pending_posts.json to s3://{bucket}/pending_posts.json")


def run():
    prompt = build_prompt()

    print(f"[{datetime.now().isoformat()}] Starting GTM Intel run...")
    print(f"Reddit lookback: {REDDIT_LOOKBACK_DAYS} days across {len(REDDIT_SUBREDDITS)} subreddits")
    print(f"Target: 3 Reddit + 2 Twitter posts, 4 Reddit drafts (2 per subreddit)")

    result = subprocess.run(
        ["claude", "--print", "--dangerously-skip-permissions"],
        input=prompt,
        text=True,
        capture_output=True,
    )

    if result.returncode != 0:
        print(f"ERROR: claude exited with code {result.returncode}", file=sys.stderr)
        print(result.stderr, file=sys.stderr)
        sys.exit(1)

    print(result.stdout)

    upload_pending_posts_to_s3()

    print(f"[{datetime.now().isoformat()}] Done.")


if __name__ == "__main__":
    run()
