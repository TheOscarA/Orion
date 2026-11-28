"""
timer_control.py — Timers & Countdowns for ORION MK2
────────────────────────────────────────────────────
Supports multiple simultaneous named timers.
Speaks aloud when each one finishes.
────────────────────────────────────────────────────
"""

import threading
import time
from datetime import datetime


# ── Active timer store ────────────────────────────
# { timer_id: {"name": str, "ends_at": float, "thread": Thread} }
_timers: dict[str, dict] = {}
_lock   = threading.Lock()
_id_counter = 0

# Injected at startup from main.py
_speak_fn       = None
_ui_transcript  = None
_ui_update_timers = None
_alert_fn         = None   # optional: plays an alert sound before announcing


def init(speak_fn, ui_transcript_fn, ui_update_timers_fn, alert_fn=None):
    """Call this once from main.py after defining speak / ui functions."""
    global _speak_fn, _ui_transcript, _ui_update_timers, _alert_fn
    _speak_fn         = speak_fn
    _ui_transcript    = ui_transcript_fn
    _ui_update_timers = ui_update_timers_fn
    _alert_fn         = alert_fn


def _next_id() -> str:
    global _id_counter
    _id_counter += 1
    return str(_id_counter)


def _timer_thread(timer_id: str, seconds: float, label: str):
    time.sleep(seconds)
    with _lock:
        if timer_id not in _timers:
            return          # was cancelled
        del _timers[timer_id]

    msg = (f"Sir, your {_human(seconds)} timer is done." if _is_unnamed(label)
           else f"Sir, your {label} timer is done.")
    if _ui_transcript:
        _ui_transcript(msg)
    if _alert_fn:
        try:
            _alert_fn()            # e.g. the timer chime, so you notice from another room
        except Exception as e:
            print(f"[Timer] Alert sound failed: {e}")
    if _speak_fn:
        _speak_fn(msg)
    if _ui_update_timers:
        _ui_update_timers(get_all_timers())


def set_timer(label: str, seconds: int) -> str:
    """
    Start a named countdown timer.
    Returns a human-readable confirmation string.
    """
    timer_id = _next_id()
    ends_at  = time.time() + seconds

    t = threading.Thread(
        target=_timer_thread,
        args=(timer_id, seconds, label),
        daemon=True,
    )

    with _lock:
        _timers[timer_id] = {"name": label, "ends_at": ends_at, "thread": t}

    t.start()

    if _ui_update_timers:
        _ui_update_timers(get_all_timers())

    if _is_unnamed(label):
        return f"{_human(seconds).capitalize()} timer set, sir."
    return f"{label.capitalize()} timer set for {_human(seconds, plural=True)}, sir."


def _is_unnamed(label: str) -> bool:
    return not label or label.strip().lower() in ("timer", "a timer", "")


def _human(seconds: float, plural: bool = False) -> str:
    """
    90 -> '1 minute and 30 second'   ("your 1 minute and 30 second timer")
    90 -> '1 minute and 30 seconds'  with plural=True ("set for …")
    """
    seconds = int(round(seconds))
    h, rem  = divmod(seconds, 3600)
    m, s    = divmod(rem, 60)
    parts = []
    unit = lambda n, word: f"{n} {word}" + ("s" if plural and n != 1 else "")
    if h: parts.append(unit(h, "hour"))
    if m: parts.append(unit(m, "minute"))
    if s: parts.append(unit(s, "second"))
    if not parts:
        return "0 second"
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def cancel_timer(label: str) -> str:
    """Cancel a timer by name. Returns a confirmation or error string."""
    with _lock:
        match = next(
            (tid for tid, t in _timers.items()
            if t["name"].lower() == label.lower()),
            None
        )
        if not match:
            return f"I could not find a timer called '{label}', sir."
        del _timers[match]

    if _ui_update_timers:
        _ui_update_timers(get_all_timers())

    return f"Timer '{label}' cancelled, sir."


def list_timers() -> str:
    """Return a spoken summary of all active timers."""
    with _lock:
        if not _timers:
            return "You have no active timers, sir."
        now   = time.time()
        lines = []
        for t in _timers.values():
            remaining = max(0, int(t["ends_at"] - now))
            mins, secs = divmod(remaining, 60)
            if mins:
                rem_str = f"{mins}m {secs}s"
            else:
                rem_str = f"{secs}s"
            lines.append(f"{t['name']} — {rem_str} remaining")
        return "Active timers: " + ". ".join(lines) + "."


def get_all_timers() -> list[dict]:
    """Return a list of timer dicts for the UI."""
    now = time.time()
    with _lock:
        return [
            {
                "id":        tid,
                "name":      t["name"],
                "remaining": max(0, int(t["ends_at"] - now)),
            }
            for tid, t in _timers.items()
        ]


_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90,
}


def parse_duration(text: str) -> int | None:
    """
    Parse natural-language duration into total seconds.
    Handles: "5 minutes", "90 secs", "1 hour 30 minutes", "25 mins",
             "one and a half minutes", "half an hour", "two and a half hours",
             "a quarter of an hour", "1.5 hours", "an hour and a half".
    Returns None if it cannot parse.
    """
    import re
    t = text.lower().replace("-", " ")
    t = re.sub(r"\bhalf an? (hour|minute)", r"0.5 \1", t)
    t = re.sub(r"\ba quarter of an? (hour|minute)", r"0.25 \1", t)
    t = re.sub(r"\bthree quarters of an? (hour|minute)", r"0.75 \1", t)
    # number words -> digits (longest first so "forty five" beats "forty")
    for word in sorted(_NUMBER_WORDS, key=len, reverse=True):
        t = re.sub(rf"\b{word}\b", str(_NUMBER_WORDS[word]), t)
    t = re.sub(r"\b([2-9]0) ([1-9])\b", lambda m: str(int(m.group(1)) + int(m.group(2))), t)  # "20 5" -> 25
    # "1 and a half hours" / "1 and 1 half"  -> 1.5 hours
    t = re.sub(r"(\d+(?:\.\d+)?) and (?:a|1) half", lambda m: str(float(m.group(1)) + 0.5), t)
    # "an hour and a half" -> "1 hour and a half" (above made it "1 hour and 1 half")
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|minutes?|mins?) and (?:a|1) half",
                lambda m: f"{float(m.group(1)) + 0.5} {m.group(2)}", t)

    total, found = 0.0, False
    patterns = [
        (r"(\d+(?:\.\d+)?)\s*h(?:ours?|rs?)?\b",          3600),
        (r"(\d+(?:\.\d+)?)\s*m(?:in(?:ute)?s?)?\b",       60),
        (r"(\d+(?:\.\d+)?)\s*s(?:ec(?:ond)?s?)?\b",       1),
    ]
    for pattern, multiplier in patterns:
        for match in re.finditer(pattern, t):
            total += float(match.group(1)) * multiplier
            found  = True
    return int(round(total)) if found and total > 0 else None