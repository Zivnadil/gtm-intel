"""
One-time helper to obtain a Reddit OAuth2 refresh token.
Works with Google SSO accounts — you authorize in the browser, paste the code here.
Loads credentials from MARKETING_KEYS in AWS Secrets Manager and stores the
refresh token back there when done.

Usage:
  python src/get_reddit_token.py [--profile explorium-dev]
"""

import argparse
import boto3
import json
import praw

parser = argparse.ArgumentParser()
parser.add_argument("--profile", default="explorium-dev")
parser.add_argument("--region", default="us-east-1")
args = parser.parse_args()

print(f"Fetching credentials from MARKETING_KEYS ({args.profile})...")
session = boto3.Session(profile_name=args.profile, region_name=args.region)
sm = session.client("secretsmanager")
secrets = json.loads(sm.get_secret_value(SecretId="MARKETING_KEYS")["SecretString"])

client_id = secrets["REDDIT_CLIENT_ID"]
client_secret = secrets["REDDIT_CLIENT_SECRET"]
redirect_uri = secrets["REDDIT_REDIRECT_URI"]

reddit = praw.Reddit(
    client_id=client_id,
    client_secret=client_secret,
    redirect_uri=redirect_uri,
    user_agent="gtm-intel-setup/1.0",
)

url = reddit.auth.url(scopes=["submit", "identity", "read"], state="setup", duration="permanent")
print("\nVisit this URL and authorize the app (you can be logged in via Google SSO):")
print(url)
print(f"\nReddit will redirect to: {redirect_uri}?code=...")
print("The page will fail to load — that's fine. Copy the full URL from your browser address bar.")

code = input("\nPaste the 'code' value from the redirect URL: ").strip()
refresh_token = reddit.auth.authorize(code)

print(f"\n✅ Got refresh token. Saving to MARKETING_KEYS...")
secrets["REDDIT_REFRESH_TOKEN"] = refresh_token
sm.put_secret_value(SecretId="MARKETING_KEYS", SecretString=json.dumps(secrets))
print("Saved. You can now run: python src/test_reddit_post.py")
