"""
ORION MK2 — gmail_control.py
────────────────────────────────────────────────────────────
Reads your Gmail (read-only — Google won't let Orion send, delete, archive
or mark anything as read). Used by skills/email.py.

Setup: switch on the Gmail API in your Google Cloud project
(console.cloud.google.com → APIs & Services → Library → Gmail API → Enable).
The first time Orion reads email, a Google sign-in page opens to approve
"read email" — see google_auth.py.
────────────────────────────────────────────────────────────
"""

import base64
import re
from email.utils import parseaddr, parsedate_to_datetime
from html import unescape

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from helpers.google_auth import get_credentials


class EmailError(Exception):
    pass


def _service():
    try:
        return build("gmail", "v1", credentials=get_credentials(), cache_discovery=False)
    except FileNotFoundError as e:
        raise EmailError(str(e))


def _explain(e: HttpError) -> EmailError:
    text = str(e)
    if "has not been used" in text or "is disabled" in text or "SERVICE_DISABLED" in text:
        link = re.search(r"https://console\.developers\.google\.com/\S+", text)
        print("[Email] The Gmail API is switched off in your Google Cloud project. Turn it on here:\n"
              f"        {link.group(0).rstrip('.') if link else 'console.cloud.google.com → APIs & Services → Library → Gmail API'}")
        return EmailError("Gmail isn't switched on in your Google project yet. The link is in the terminal.")
    if "insufficient" in text.lower() or "scope" in text.lower():
        return EmailError("I don't have permission to read your email yet. Restart me and approve it when Google asks.")
    return EmailError(f"Gmail said no: {e.reason if hasattr(e, 'reason') else text[:120]}")


def _header(headers, name):
    return next((h["value"] for h in headers if h["name"].lower() == name.lower()), "")


def _summary(msg: dict) -> dict:
    headers = msg.get("payload", {}).get("headers", [])
    name, addr = parseaddr(_header(headers, "From"))
    try:
        when = parsedate_to_datetime(_header(headers, "Date"))
    except (TypeError, ValueError):
        when = None
    return {
        "id":       msg["id"],
        "from":     name or addr,
        "address":  addr,
        "subject":  _header(headers, "Subject") or "(no subject)",
        "date":     when,
        "snippet":  unescape(msg.get("snippet", "")),
        "unread":   "UNREAD" in msg.get("labelIds", []),
    }


def find(query: str, limit: int = 12) -> list[dict]:
    """Emails matching a Gmail search (same syntax as the Gmail search box), newest first."""
    try:
        svc  = _service()
        refs = svc.users().messages().list(userId="me", q=query, maxResults=limit).execute()
        out  = []
        for ref in refs.get("messages", []):
            msg = svc.users().messages().get(
                userId="me", id=ref["id"], format="metadata",
                metadataHeaders=["From", "Subject", "Date"]).execute()
            out.append(_summary(msg))
        return out
    except HttpError as e:
        raise _explain(e)


def unread(category: str = "primary", days: int = 3, limit: int = 12) -> list[dict]:
    """Unread inbox emails from the last few days. category: primary, promotions,
    social, updates, or "all"."""
    q = f"in:inbox is:unread newer_than:{days}d"
    if category and category != "all":
        q += f" category:{category}"
    return find(q, limit)


def _walk(part, kind):
    if part.get("mimeType") == kind and part.get("body", {}).get("data"):
        yield base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", "replace")
    for p in part.get("parts", []) or []:
        yield from _walk(p, kind)


def body(message_id: str, max_chars: int = 6000) -> str:
    """The readable text of one email."""
    try:
        msg = _service().users().messages().get(userId="me", id=message_id, format="full").execute()
    except HttpError as e:
        raise _explain(e)
    payload = msg.get("payload", {})
    text = next(_walk(payload, "text/plain"), None)
    if not text:
        html = next(_walk(payload, "text/html"), "") or msg.get("snippet", "")
        html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
        html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", html)
        text = unescape(re.sub(r"<[^>]+>", " ", html))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return text[:max_chars]
