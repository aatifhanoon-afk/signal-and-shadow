"""Run ONCE on your own computer to get a YouTube refresh token.

    pip install google-auth-oauthlib
    python get_youtube_token.py client_secret.json

A browser opens -> sign in with the Google account that owns the channel ->
pick the channel -> allow. Copy the three printed values into GitHub secrets.
Never commit client_secret.json or the token.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

path = sys.argv[1] if len(sys.argv) > 1 else "client_secret.json"
flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
info = json.load(open(path))
client = info.get("installed") or info.get("web")
print("\nAdd these as GitHub repository secrets:\n")
print("YT_CLIENT_ID     =", client["client_id"])
print("YT_CLIENT_SECRET =", client["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
