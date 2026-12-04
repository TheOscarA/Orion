"""
How much of your Claude plan is left — the 5-hour and weekly limits
(shared by Claude Code and claude.ai chats).

The numbers come from Claude Code's status line (helpers/claude_statusline.py),
which saves them to claude_usage.json whenever Claude Code is open. So they're
as fresh as the last time you used Claude Code — Orion says how old they are.
"""
import json
import time
from datetime import datetime
from pathlib import Path

from orion import skill, say, show_card

USAGE_FILE = Path(__file__).resolve().parent.parent / "claude_usage.json"
STALE_AFTER = 15 * 60         # mention the age of the numbers past this (seconds)


def _when(ts: float) -> str:
    """'at 18:40' today, 'tomorrow at 09:00', or 'on Tuesday at 09:00'."""
    t = datetime.fromtimestamp(ts)
    days = (t.date() - datetime.now().date()).days
    clock = t.strftime("%H:%M")
    if days <= 0:
        return f"at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    return f"on {t.strftime('%A')} at {clock}"


def _ago(seconds: float) -> str:
    mins = int(seconds // 60)
    if mins < 60:
        return f"{mins} minute{'s' * (mins != 1)} ago"
    hours = mins // 60
    if hours < 24:
        return f"{hours} hour{'s' * (hours != 1)} ago"
    return f"{hours // 24} day{'s' * (hours // 24 != 1)} ago"


def _describe(w: dict | None, name: str, now: float):
    """(spoken, card line) for one window, or (None, None) if unknown."""
    if not w:
        return None, None
    resets = w.get("resets_at")
    if resets and resets <= now:
        return (f"your {name} limit has reset since I last checked",
                f"{name.capitalize()}: reset ✓")
    pct = round(w["pct"])
    which = f", which resets {_when(resets)}" if resets else ""
    return (f"you've used {pct} percent of your {name} limit{which}",
            f"{name.capitalize()}: {pct}% used" + (f" · resets {_when(resets)}" if resets else ""))


@skill(
    group="info",
    description="""
        How much of sir's Claude plan is used / left (the 5-hour and weekly limits
        for Claude Code and claude.ai). Shows a card.
        NOT for Orion's own model, the computer's CPU/RAM, or anything else.
    """,
    examples=["how much claude have i got left", "what's my claude usage",
              "am i near my claude limit"],
    fast=[
        r"(?:what(?:'s| is) )?(?:my )?claude (?:usage|limits?)",
        r"how much claude (?:have i got|do i have|is) left|how much claude(?: usage)? left",
    ],
)
def cmd_claude_usage():
    try:
        data = json.loads(USAGE_FILE.read_text("utf-8"))
    except FileNotFoundError:
        say("I haven't had any Claude usage figures yet, sir. Open Claude Code and send it "
            "a message, and I'll pick them up.")
        return
    except Exception:
        say("The Claude usage file is unreadable, sir. Using Claude Code once will refresh it.")
        return

    now = time.time()
    five_said, five_line = _describe(data.get("five_hour"), "5-hour", now)
    week_said, week_line = _describe(data.get("seven_day"), "weekly", now)
    if not (five_said or week_said):
        say("Claude Code hasn't reported your limits yet, sir. Send it a message first.")
        return

    age = now - data.get("updated", now)
    lines = [l for l in (five_line, week_line) if l]
    lines.append(f"As of {_ago(age)}" if age > STALE_AFTER else "Up to date")
    show_card("Claude usage", lines)

    spoken = ", and ".join(s for s in (five_said, week_said) if s)
    note = f" That's as of {_ago(age)}, when you last used Claude Code." if age > STALE_AFTER else ""
    say(f"{spoken[0].upper()}{spoken[1:]}, sir.{note}")
