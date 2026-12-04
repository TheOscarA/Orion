"""
calendar_control.py — Google Calendar integration for ORION MK2
────────────────────────────────────────────────────────────────
Install dependencies:
    pip install google-auth google-auth-oauthlib google-auth-httplib2
                google-api-python-client dateparser

Setup (one-time):
    1. Go to https://console.cloud.google.com/
    2. Create a project → Enable "Google Calendar API"
    3. Credentials → Create OAuth 2.0 Client ID → Desktop App
    4. Download JSON → save as  credentials.json  next to this file
    5. First run opens a browser for you to authorise — token.json
       is then saved automatically for all future runs.
────────────────────────────────────────────────────────────────
"""

import datetime

import re

import dateparser
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# ── Auth — one Google login for calendar, tasks and email (google_auth.py) ──
from helpers.google_auth import get_credentials

# London timezone — change if needed
TIMEZONE = "Europe/London"


def _get_service():
    """Authenticate and return a Google Calendar API service object."""
    return build("calendar", "v3", credentials=get_credentials())


# ── Helpers ───────────────────────────────────────────────

def _parse_dt(date_str: str, time_str: str | None = None) -> datetime.datetime | None:
    """Turn natural-language date/time strings into a datetime object."""
    combined = f"{date_str} {time_str}" if time_str else date_str
    # "this year" / "of this year" confuses dateparser ("12th of December this
    # year" -> nothing), and the future is preferred anyway, so drop it.
    combined = re.sub(r"\b(?:of )?this year\b", "", combined, flags=re.I)
    combined = re.sub(r"\s+", " ", combined).strip()
    return dateparser.parse(
        combined,
        settings={
            "PREFER_DATES_FROM": "future",
            "TIMEZONE": TIMEZONE,
            "RETURN_AS_TIMEZONE_AWARE": True,
        },
    )


def _ordinal(n: int) -> str:
    """Return the ordinal string for a number e.g. 1 -> 1st, 3 -> 3rd."""
    if 11 <= n % 100 <= 13:
        return f"{n}th"
    return f"{n}{['th','st','nd','rd','th','th','th','th','th','th'][n % 10]}"


def _fmt_dt(iso_str: str) -> str:
    """
    Convert an ISO datetime string to a natural spoken format.
    Works on Windows and Linux (avoids %-I which is Linux-only).

    Examples:
        '2026-04-06'           -> 'Monday the 6th of April'
        '2026-04-06T14:00:00'  -> 'Monday the 6th of April at 2 in the afternoon'
        '2026-04-06T09:30:00'  -> 'Monday the 6th of April at half past 9 in the morning'
    """
    try:
        if "T" in iso_str:
            dt        = datetime.datetime.fromisoformat(iso_str)
            date_part = _fmt_date(dt.date())
            time_part = _fmt_time(dt.hour, dt.minute)
            return f"{date_part} at {time_part}"
        else:
            dt = datetime.date.fromisoformat(iso_str)
            return _fmt_date(dt)
    except Exception:
        return iso_str


def _fmt_date(d: datetime.date) -> str:
    """e.g. 'Monday the 6th of April'"""
    return f"{d.strftime('%A')} the {_ordinal(d.day)} of {d.strftime('%B')}"


def _fmt_time(hour: int, minute: int) -> str:
    """
    Convert hour/minute to a natural spoken time string.
    e.g. 14:00 -> '2 in the afternoon'
         09:30 -> 'half past 9 in the morning'
         13:15 -> 'quarter past 1 in the afternoon'
         07:45 -> 'quarter to 8 in the morning'
    """
    period  = "in the morning" if hour < 12 else ("at noon" if hour == 12 and minute == 0 else "in the afternoon" if hour < 17 else "in the evening")
    h12     = hour % 12 or 12

    if minute == 0:
        time_str = f"{h12}"
    elif minute == 15:
        time_str = f"quarter past {h12}"
    elif minute == 30:
        time_str = f"half past {h12}"
    elif minute == 45:
        next_h = (h12 % 12) + 1
        time_str = f"quarter to {next_h}"
    else:
        time_str = f"{h12}:{str(minute).zfill(2)}"

    if hour == 12 and minute == 0:
        return "noon"
    if hour == 0 and minute == 0:
        return "midnight"
    return f"{time_str} {period}"


def _event_to_dict(event: dict) -> dict:
    """Normalise a raw Google Calendar event into a clean dict."""
    start_raw = event["start"].get("dateTime", event["start"].get("date", ""))
    end_raw   = event["end"].get("dateTime",   event["end"].get("date",   ""))
    return {
        "id":          event["id"],
        "title":       event.get("summary", "Untitled"),
        "start":       start_raw,
        "end":         end_raw,
        "start_human": _fmt_dt(start_raw),
        "description": event.get("description", ""),
        "location":    event.get("location", ""),
        # Set by Google on every occurrence of a repeating event
        "recurring_id": event.get("recurringEventId", ""),
    }


def _repeat_phrase(starts: list[str]) -> str:
    """
    Describe how a repeating event repeats, from its occurrence start times.
    e.g. every 7 days on a Wednesday at 9am -> 'every Wednesday at 9 in the morning'
    """
    try:
        dts = [
            datetime.datetime.fromisoformat(s) if "T" in s
            else datetime.datetime.combine(datetime.date.fromisoformat(s), datetime.time())
            for s in starts
        ]
    except Exception:
        return "repeating"
    gaps = {(b.date() - a.date()).days for a, b in zip(dts, dts[1:])}
    timed = "T" in starts[0]
    at = f" at {_fmt_time(dts[0].hour, dts[0].minute)}" if timed else ""
    if gaps == {7}:
        return f"every {dts[0].strftime('%A')}{at}"
    if gaps == {1}:
        return f"every day{at}"
    if gaps == {14}:
        return f"every other {dts[0].strftime('%A')}{at}"
    return f"repeating{at}"


def group_recurring(events: list[dict]) -> list[dict]:
    """
    Collapse repeating events into one entry each, keeping time order.
    The first (next) occurrence is kept, with extra fields:
        repeat      — e.g. 'every Wednesday at 9 in the morning' ('' if one-off)
        occurrences — how many times it appeared in the list
    """
    groups: dict[str, dict] = {}
    order:  list[str]       = []
    for e in events:
        key = e.get("recurring_id") or f"single:{e['id']}"
        if key not in groups:
            groups[key] = {**e, "repeat": "", "occurrences": 0, "_starts": []}
            order.append(key)
        groups[key]["occurrences"] += 1
        groups[key]["_starts"].append(e["start"])
    out = []
    for key in order:
        g = groups[key]
        if g["occurrences"] > 1:
            g["repeat"] = _repeat_phrase(g["_starts"])
        del g["_starts"]
        out.append(g)
    return out


def describe_event(e: dict) -> str:
    """One spoken line for an event (grouped or single)."""
    if e.get("repeat"):
        return f"{e['title']}, {e['repeat']}, next on {_fmt_date_only(e['start'])}"
    return f"{e['title']} on {e['start_human']}"


def _fmt_date_only(iso_str: str) -> str:
    try:
        return _fmt_date(datetime.date.fromisoformat(iso_str[:10]))
    except Exception:
        return iso_str


# ── Public API ────────────────────────────────────────────

def get_upcoming_events(max_results: int = 8) -> list[dict]:
    """
    Return the next `max_results` calendar events as a list of clean dicts.
    Raises CalendarError on failure.
    """
    try:
        service = _get_service()
        now     = datetime.datetime.utcnow().isoformat() + "Z"

        raw = service.events().list(
            calendarId   = "primary",
            timeMin      = now,
            maxResults   = max_results,
            singleEvents = True,
            orderBy      = "startTime",
        ).execute()

        return [_event_to_dict(e) for e in raw.get("items", [])]

    except HttpError as e:
        raise CalendarError(f"Google API error: {e}") from e


def create_event(
    title:            str,
    date_str:         str,
    time_str:         str | None = None,
    duration_minutes: int        = 60,
    description:      str        = "",
    location:         str        = "",
) -> dict:
    """
    Create a new calendar event.

    Parameters
    ----------
    title            : event name, e.g. "Team standup"
    date_str         : natural language date, e.g. "tomorrow", "next Friday"
    time_str         : natural language time, e.g. "3pm", "half past 2"
                       If omitted an all-day event is created.
    duration_minutes : length of timed events (default 60)
    description      : optional notes
    location         : optional location string
    """
    try:
        service   = _get_service()
        parsed_dt = _parse_dt(date_str, time_str)

        if parsed_dt is None:
            raise CalendarError(
                f"Could not understand the date/time: '{date_str} {time_str}'"
            )

        if time_str:
            end_dt = parsed_dt + datetime.timedelta(minutes=duration_minutes)
            body   = {
                "summary":     title,
                "description": description,
                "location":    location,
                "start": {"dateTime": parsed_dt.isoformat(), "timeZone": TIMEZONE},
                "end":   {"dateTime": end_dt.isoformat(),    "timeZone": TIMEZONE},
            }
        else:
            date_only = parsed_dt.date()
            next_day  = date_only + datetime.timedelta(days=1)
            body      = {
                "summary":     title,
                "description": description,
                "location":    location,
                "start": {"date": date_only.isoformat()},
                "end":   {"date": next_day.isoformat()},
            }

        created = service.events().insert(calendarId="primary", body=body).execute()
        return _event_to_dict(created)

    except HttpError as e:
        raise CalendarError(f"Google API error: {e}") from e


def set_reminder(
    title:                  str,
    date_str:               str,
    time_str:               str,
    reminder_minutes_before: int = 10,
) -> dict:
    """
    Create an event with an email + popup reminder.

    Parameters
    ----------
    title                   : reminder text, e.g. "Take medication"
    date_str                : natural language date, e.g. "tomorrow"
    time_str                : natural language time, e.g. "9am"
    reminder_minutes_before : how many minutes before to alert (default 10)
    """
    try:
        service   = _get_service()
        parsed_dt = _parse_dt(date_str, time_str)

        if parsed_dt is None:
            raise CalendarError(
                f"Could not understand the date/time: '{date_str} {time_str}'"
            )

        end_dt = parsed_dt + datetime.timedelta(minutes=30)

        body = {
            "summary": title,
            "start":   {"dateTime": parsed_dt.isoformat(), "timeZone": TIMEZONE},
            "end":     {"dateTime": end_dt.isoformat(),    "timeZone": TIMEZONE},
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": reminder_minutes_before},
                    {"method": "email", "minutes": reminder_minutes_before},
                ],
            },
        }

        created = service.events().insert(calendarId="primary", body=body).execute()
        return _event_to_dict(created)

    except HttpError as e:
        raise CalendarError(f"Google API error: {e}") from e


_SEARCH_SKIP = set("""a an the my me i to of on in at for is am are was be it its
going go when what whats what's where do does did have has got any anything something
calendar diary schedule event events thing things""".split())


def search_events(query: str, days_ahead: int = 365, max_results: int = 25) -> list[dict]:
    """
    Upcoming events matching `query` (Google's own search: title, description,
    location). Tries the whole phrase first, then each word on its own, so
    "going to the cinema" still finds "Cinema with Sam".
    Raises CalendarError on failure.
    """
    words = [w for w in re.findall(r"[\w']+", (query or "").lower()) if w not in _SEARCH_SKIP]
    if not words:
        return []
    now   = datetime.datetime.utcnow()
    found: dict[str, dict] = {}
    try:
        service = _get_service()
        for q in [" ".join(words)] + (words if len(words) > 1 else []):
            raw = service.events().list(
                calendarId   = "primary",
                q            = q,
                timeMin      = now.isoformat() + "Z",
                timeMax      = (now + datetime.timedelta(days=days_ahead)).isoformat() + "Z",
                maxResults   = max_results,
                singleEvents = True,
                orderBy      = "startTime",
            ).execute()
            for e in raw.get("items", []):
                found.setdefault(e["id"], _event_to_dict(e))
            if found:
                break                     # the whole phrase (or this word) matched — done
    except HttpError as e:
        raise CalendarError(f"Google API error: {e}") from e
    return sorted(found.values(), key=lambda e: e["start"])


def format_search_for_speech(query: str, events: list[dict]) -> str:
    """e.g. "Cinema with Sam is on Saturday the 12th of December at 7 in the evening, sir." """
    if not events:
        return f"I can't find anything about {query} on your calendar, sir."
    grouped = group_recurring(events)
    if len(grouped) == 1:
        e = grouped[0]
        if e.get("repeat"):
            return f"{e['title']} is {e['repeat']}, next on {_fmt_date_only(e['start'])}, sir."
        return f"{e['title']} is on {e['start_human']}, sir."
    lines = [f"I found {len(grouped)} things, sir."]
    lines += [f"{describe_event(e)}." for e in grouped[:3]]
    if len(grouped) > 3:
        lines.append(f"And {len(grouped) - 3} more.")
    return " ".join(lines)


def parse_day(day_str: str) -> datetime.date | None:
    """'today', 'tomorrow', 'Friday', 'the 12th', 'next Monday' -> a date."""
    text = (day_str or "").strip().lower()
    today = datetime.date.today()
    if text in ("today", "tonight", "this evening", "this morning", "this afternoon"):
        return today
    if text == "tomorrow":
        return today + datetime.timedelta(days=1)
    parsed = _parse_dt(day_str)
    return parsed.date() if parsed else None


def events_on(day: datetime.date, events: list[dict]) -> list[dict]:
    """Keep only the events that start on `day`."""
    return [e for e in events if e["start"][:10] == day.isoformat()]


def day_phrase(day: datetime.date) -> str:
    """'today', 'tomorrow', or 'on Friday the 6th of November'."""
    today = datetime.date.today()
    if day == today:
        return "today"
    if day == today + datetime.timedelta(days=1):
        return "tomorrow"
    return f"on {_fmt_date(day)}"


def format_day_for_speech(day: datetime.date, events: list[dict]) -> str:
    """e.g. "Tomorrow you've got Dolphin Standup at 9 in the morning, sir." """
    when = day_phrase(day)
    if not events:
        return f"Nothing on your calendar {when}, sir."

    def one(e):
        if "T" in e["start"]:
            t = datetime.datetime.fromisoformat(e["start"])
            return f"{e['title']} at {_fmt_time(t.hour, t.minute)}"
        return f"{e['title']}, all day"

    items = [one(e) for e in events]
    listed = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
    return f"{when.capitalize()} you've got {listed}, sir."


def format_events_for_speech(events: list[dict]) -> str:
    """
    Turn a list of event dicts into a natural spoken sentence.
    Repeating events are mentioned once ("every Wednesday…") rather
    than once per week.
    """
    if not events:
        return "You have no upcoming events, sir."

    grouped = events if any("repeat" in e for e in events) else group_recurring(events)

    if len(grouped) == 1:
        return f"You have one thing coming up: {describe_event(grouped[0])}."

    lines = ["Here's what's coming up, sir."]
    for e in grouped[:5]:          # speak at most 5 to avoid a wall of text
        lines.append(f"{describe_event(e)}.")
    if len(grouped) > 5:
        lines.append(f"And {len(grouped) - 5} more after that.")
    return " ".join(lines)


def delete_event(title: str, date_str: str = "") -> str:
    """
    Delete a calendar event by partial title match.
    If date_str is provided it narrows the search to events around that date.
    Returns a spoken confirmation string.
    """
    try:
        service = _get_service()
        now     = datetime.datetime.utcnow().isoformat() + "Z"

        raw = service.events().list(
            calendarId   = "primary",
            timeMin      = now,
            maxResults   = 50,
            singleEvents = True,
            orderBy      = "startTime",
        ).execute()

        events     = raw.get("items", [])
        title_low  = title.strip().lower()

        # Filter by title match
        matches = [
            e for e in events
            if title_low in e.get("summary", "").lower()
        ]

        # Narrow by date if provided
        if date_str and matches:
            parsed = _parse_dt(date_str)
            if parsed:
                target_date = parsed.date()
                narrowed = []
                for e in matches:
                    start_raw = e["start"].get("dateTime", e["start"].get("date", ""))
                    try:
                        if "T" in start_raw:
                            event_date = datetime.datetime.fromisoformat(start_raw).date()
                        else:
                            event_date = datetime.date.fromisoformat(start_raw)
                        if event_date == target_date:
                            narrowed.append(e)
                    except Exception:
                        continue
                if narrowed:
                    matches = narrowed

        if not matches:
            return f"I could not find any upcoming event matching '{title}', sir."

        # Delete all matches (usually just one)
        deleted_titles = []
        for e in matches:
            service.events().delete(
                calendarId = "primary",
                eventId    = e["id"],
            ).execute()
            deleted_titles.append(e.get("summary", "Untitled"))

        if len(deleted_titles) == 1:
            return f"Done, sir. I have removed '{deleted_titles[0]}' from your calendar."
        return f"Done, sir. I removed {len(deleted_titles)} events: {', '.join(deleted_titles)}."

    except HttpError as e:
        raise CalendarError(f"Google API error: {e}") from e


# ── Custom exception ──────────────────────────────────────

class CalendarError(Exception):
    """Raised when any calendar operation fails."""