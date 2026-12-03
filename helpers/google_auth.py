"""
ORION MK2 — google_auth.py
────────────────────────────────────────────────────────────
One Google sign-in for everything: Calendar, Tasks and Gmail (read-only).

Uses credentials.json (from Google Cloud Console) and saves your login in
token.json. If a permission is added here later (like Gmail was), Orion
notices your saved login doesn't have it and opens the Google sign-in page
once to ask — no need to delete token.json yourself.

Each Google API also has to be switched on in your Google Cloud project
(APIs & Services → Library): Google Calendar API, Google Tasks API, Gmail API.
────────────────────────────────────────────────────────────
"""

import json
import os
from threading import Lock

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/tasks",
    "https://www.googleapis.com/auth/gmail.readonly",    # read only — can't send or delete
]

_BASE            = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREDENTIALS_FILE = os.path.join(_BASE, "credentials.json")
TOKEN_FILE       = os.path.join(_BASE, "token.json")

_lock = Lock()      # calendar, tasks and email can all ask at startup — one sign-in at a time


def get_credentials() -> Credentials:
    """Your Google login, signing in (in the browser) if needed."""
    with _lock:
        creds = None
        if os.path.exists(TOKEN_FILE):
            with open(TOKEN_FILE, encoding="utf-8") as f:
                info = json.load(f)
            granted = set(info.get("scopes") or [])
            if set(SCOPES) <= granted:
                creds = Credentials.from_authorized_user_info(info, SCOPES)
            else:
                missing = ", ".join(s.rsplit("/", 1)[-1] for s in set(SCOPES) - granted)
                print(f"[Google] New permission needed ({missing}) — opening Google sign-in…")

        if creds and creds.valid:
            return creds
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(
                    "credentials.json not found. Download it from Google Cloud Console "
                    "and place it next to main.py.")
            flow  = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
        return creds
