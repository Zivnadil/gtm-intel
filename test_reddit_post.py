"""
Test Reddit posting. Fetches credentials from MARKETING_KEYS in AWS Secrets Manager
and posts a test submission to r/test (Reddit's official sandbox — posts auto-delete).

Usage:
  python3 src/test_reddit_post.py [--profile explorium-dev] [--region us-east-1]
"""

import argparse
import boto3
import json
import praw

parser = argparse.ArgumentParser()
parser.add_argument("--profile", default="explorium-dev")
parser.add_argument("--region", default="us-east-1")
args = parser.parse_args()

print(f"Fetching credentials from MARKETING_KEYS ({args.profile} / {args.region})...")
session = boto3.Session(profile_name=args.profile, region_name=args.region)
sm = session.client("secretsmanager")
secrets = json.loads(sm.get_secret_value(SecretId="MARKETING_KEYS")["SecretString"])

print("Connecting to Reddit...")
reddit = praw.Reddit(
    client_id=secrets["REDDIT_SCRIPT_CLIENT_ID"],
    client_secret=secrets["REDDIT_SCRIPT_CLIENT_SECRET"],
    username=secrets["Reddit_Username"],
    password=secrets["Reddit_Password"],
    user_agent="gtm-intel/1.0",
)

print(f"Logged in as: u/{reddit.user.me().name}")

print("Posting to r/test...")
sub = reddit.subreddit("test").submit(
    title="GTM Intel bot test post — ignore",
    selftext="This is an automated test from the GTM Intel bot. It will auto-delete.",
)

print(f"\n✅ Success! Post URL: https://reddit.com{sub.permalink}")
