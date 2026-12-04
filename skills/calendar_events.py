"""Google Calendar: reading, adding events and reminders."""
import re
import time as _time
from datetime import date as _date, timedelta

from helpers.fast_path import is_just
from orion import (skill, before_request, say, speak, speak_while, play_sound, remember_exchange,
                   show_widget, ui_show_transcript, ui_update_calendar)
from helpers.calendar_control import (get_upcoming_events, create_event, set_reminder,
                              format_events_for_speech, CalendarError, group_recurring,
                              describe_event, parse_day, events_on, day_phrase,
                              format_day_for_speech, _parse_dt, search_events,
                              format_search_for_speech)


def _calendar_for_day(day_text: str):
    """'What have I got tomorrow / on Friday?' — just that day."""
    day = parse_day(day_text)
    if not day:
        say(f"I'm not sure which day you mean by '{day_text}', sir.")
        return
    try:
        events = speak_while("Checking your calendar, sir.",
                             get_upcoming_events, max_results=60)
    except CalendarError as e:
        play_sound("error")
        say(f"I could not access your calendar, sir. {e}")
        return
    todays  = events_on(day, events)
    summary = format_day_for_speech(day, todays)
    show_widget("calendar", todays)
    say(summary)
    remember_exchange(f"What's on my calendar {day_phrase(day)}?", summary)


def get_calendar_events(limit: int = 8) -> list[dict]:
    """
    Upcoming events with repeating ones collapsed into a single entry.
    Fetches a wider window first so a weekly event can't fill every slot.
    """
    return group_recurring(get_upcoming_events(max_results=25))[:limit]


def _refresh_widget():
    events = get_calendar_events()
    ui_update_calendar(events)
    show_widget("calendar", events)


def _calendar_find(find: str, day_text: str = ""):
    """'When am I going to the cinema?' / 'Is Doomsday on my calendar?'"""
    try:
        events = speak_while("Checking your calendar, sir.", search_events, find)
    except CalendarError as e:
        play_sound("error")
        say(f"I could not access your calendar, sir. {e}")
        return
    day = parse_day(day_text) if day_text else None
    if day:
        events = events_on(day, events)
    summary = format_search_for_speech(find, events)
    show_widget("calendar", events)
    say(summary)
    details = " | ".join(describe_event(e) for e in events) or "Nothing found."
    remember_exchange(f"Is '{find}' on my calendar?", details)


@skill(group="calendar", description="""
    Read out Google Calendar events and show a calendar widget.
    day — only for a specific day: "today", "tomorrow", "Friday", "the 12th".
          Leave it out for everything coming up.
    find — a word to search the calendar for, when sir asks WHEN something is or
           WHETHER it's on his calendar. Just the key word(s), e.g. "cinema", "dentist".
    e.g. "what's on my calendar" -> {}, "what have I got tomorrow" -> {"day": "tomorrow"},
         "do I have anything on Friday" -> {"day": "Friday"},
         "when am I going to the cinema" -> {"find": "cinema"},
         "is the dentist on my calendar" -> {"find": "dentist"},
         "when's my interview" -> {"find": "interview"},
         after talking about a film, "is it on my calendar?" -> {"find": "<the film's name>"}
    """, fast=[
        (r"what(?:'s| is) on my calendar today|what(?:'s| is) my schedule today"
         r"|do i have anything (?:on )?today|what have i got (?:on )?today", lambda m: {"day": "today"}),
        r"what(?:'s| is) on my calendar|(?:read|show)(?: me)? my calendar|what(?:'s| is) my schedule(?: like)?",
    ])
def cmd_calendar_read(day: str = "", find: str = ""):
    if find and find.strip():
        return _calendar_find(find.strip(), day)
    if day:
        return _calendar_for_day(day)
    ui_show_transcript("Fetching calendar events...")
    try:
        events  = speak_while("Checking your calendar, sir.", get_calendar_events)
        summary = format_events_for_speech(events)
        ui_update_calendar(events)
        show_widget("calendar", events)
        say(summary)
        # Store full event details in history so follow-up questions
        # like "what time is the first one" or "add it to my tasks" work
        events_text = " | ".join(describe_event(e) for e in events) \
            if events else "No upcoming events."
        remember_exchange("What is on my calendar?", events_text)
    except CalendarError as e:
        play_sound("error")
        say(f"I could not access your calendar, sir. {e}")


# ── Checking the date before adding anything ──────────────
# The date reader quietly gets some things wrong ("the 9th" with no month came
# out as September) and can't read others ("next week Wednesday"). So: if a
# date has no month, or can't be read, Orion suggests one and asks first.
_MONTH    = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b", re.I)
_RELATIVE = re.compile(r"\b(today|tonight|tomorrow|tmrw|in \w+ (day|days|week|weeks)|a week today)\b", re.I)
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _say_date(d: _date) -> str:
    return f"{d.strftime('%A')} the {_ordinal(d.day)} of {d.strftime('%B')}"


def _as_text(d: _date) -> str:
    return f"{d.day} {d.strftime('%B %Y')}"          # a form the date reader always gets right


def _guess(date_text: str) -> _date | None:
    """A sensible guess at a date the reader can't be trusted with — to confirm, never to use blind."""
    t, today = date_text.lower(), _date.today()
    day = next((i for i, w in enumerate(_WEEKDAYS) if w in t), None)
    if day is not None:
        if "next week" in t or "week on" in t or "after next" in t:
            start = today + timedelta(days=7 - today.weekday())       # Monday of next week
            return start + timedelta(days=day + (7 if "after next" in t else 0))
        ahead = (day - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    m = re.search(r"\b(\d{1,2})\s*/\s*(\d{1,2})\b", t)                  # 9/12 = 9th December (UK)
    if m:
        dd, mm = int(m.group(1)), int(m.group(2))
        for year in (today.year, today.year + 1):
            try:
                d = _date(year, mm, dd)
            except ValueError:
                return None
            if d >= today:
                return d
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", t)                  # "the 9th" — this month or next
    if m:
        dd = int(m.group(1))
        y, mo = today.year, today.month
        for _ in range(3):
            try:
                d = _date(y, mo, dd)
                if d >= today:
                    return d
            except ValueError:
                pass
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return None


def _date_ok(date_text: str, time_text: str) -> bool:
    """Can the date be trusted as it is?"""
    if not (_MONTH.search(date_text) or _RELATIVE.search(date_text)
            or any(w in date_text.lower() for w in _WEEKDAYS)):
        return False                                   # "the 9th", "9/12" — no month
    if re.search(r"\b\d{1,2}\s*/\s*\d{1,2}\b", date_text):
        return False                                   # 9/12 would be read the American way
    return _parse_dt(date_text, time_text or None) is not None


_pending: dict | None = None     # an event waiting for "yes" / the right date


def _ask_about_date(kind: str, args: dict) -> bool:
    """If the date needs checking, ask and remember the event. True if Orion asked."""
    global _pending
    date_text = str(args.get("date") or "")
    if date_text and _date_ok(date_text, args.get("time", "")):
        return False
    guess = _guess(date_text) if date_text else None
    _pending = {"kind": kind, "args": dict(args), "guess": guess, "at": _time.time()}
    what = args.get("title", "that")
    if guess:
        say(f"Just to check, sir — {what} on {_say_date(guess)}?")
    else:
        say(f"Which day is {what}, sir? Give me the date with the month.")
    return True


_YES = ["yes", "yeah", "yep", "yup", "correct", "that's right", "that's it", "sure", "please", "go on", "do it"]
_NO  = ["no", "nah", "nope", "not that", "wrong", "that's wrong"]
_LOOKS_LIKE_A_DATE = re.compile(r"\d|today|tomorrow|tonight|next|week|"
                                + "|".join(_WEEKDAYS)
                                + r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)


@before_request
def _answer_date_question(user_input: str) -> bool:
    """Answers to "Just to check — Wednesday the 9th?" / "Which day is it?"."""
    global _pending
    p = _pending
    if not p or _time.time() - p["at"] > 120:
        _pending = None
        return False
    if p["guess"] and is_just(user_input, _YES):
        _pending = None
        return _finish(p, _as_text(p["guess"]))
    if is_just(user_input, _NO):
        p.update(guess=None, at=_time.time())
        say("What date should it be, sir?")
        return True
    if not _LOOKS_LIKE_A_DATE.search(user_input):
        _pending = None                                 # moved on to something else
        return False
    said = re.sub(r"^(?:no,? )?(?:it's |it is |make it |i meant |on |the |for )+", "", user_input.strip(), flags=re.I)
    if _date_ok(said, p["args"].get("time", "")):
        _pending = None
        return _finish(p, said)
    guess = _guess(said)
    if guess:
        p.update(guess=guess, at=_time.time())
        say(f"{_say_date(guess)}, sir?")
        return True
    say("I still can't place that date, sir. Try the day and month, like the 9th of December.")
    p["at"] = _time.time()
    return True


def _finish(p: dict, date_text: str) -> bool:
    args = dict(p["args"], date=date_text)
    print(f"[Calendar] Date confirmed: {date_text}")
    (_create if p["kind"] == "create" else _reminder)(**args)
    return True


@skill(group="calendar", description="""
    Create a new Google Calendar event.
    e.g. "add a meeting called Team Sync tomorrow at 2pm"
    """)
def cmd_calendar_create(title: str, date: str, time: str = "", duration: int = 60):
    if _ask_about_date("create", dict(title=title, date=date, time=time, duration=duration)):
        return
    _create(title, date, time, duration)


def _create(title: str, date: str, time: str = "", duration: int = 60):
    speak(f"Creating an event called {title}, sir.")
    ui_show_transcript(f"Creating: {title} on {date} {time}".strip())
    try:
        event = create_event(title=title, date_str=date, time_str=time or None,
                             duration_minutes=duration)
        say(f"Done, sir. I have added {event['title']} "
            f"to your calendar on {event['start_human']}.")
        _refresh_widget()
    except CalendarError as e:
        play_sound("error")
        say(f"I could not create that event, sir. {e}")


@skill(group="calendar", description="""
    Create a calendar event with a reminder at a specific future date/time.
    ONLY use for reminders at a specific date or time of day.
    e.g. "remind me to take my medication tomorrow at 9am",
        "remind me about the dentist on Friday at 2pm"
    NEVER use for relative time like 'in 4 minutes' — use cmd_set_timer for those.
    remind_before = minutes BEFORE the event to alert, default 10.
    """)
def cmd_calendar_reminder(title: str, date: str, time: str, remind_before: int = 10):
    # Guard — if no specific date was given, route to a timer instead
    if not date or not date.strip():
        say("I need a specific date for a calendar reminder, sir. If you meant a short "
            "countdown, try saying set a timer instead.")
        return
    if _ask_about_date("reminder", dict(title=title, date=date, time=time, remind_before=remind_before)):
        return
    _reminder(title, date, time, remind_before)


def _reminder(title: str, date: str, time: str, remind_before: int = 10):
    speak(f"Setting a reminder for {title}, sir.")
    ui_show_transcript(f"Reminder: {title} on {date} at {time}")
    try:
        event = set_reminder(title=title, date_str=date, time_str=time,
                             reminder_minutes_before=remind_before)
        say(f"Reminder set, sir. I will alert you {remind_before} minutes "
            f"before {event['title']} on {event['start_human']}.")
        _refresh_widget()
    except CalendarError as e:
        play_sound("error")
        say(f"I could not set that reminder, sir. {e}")
