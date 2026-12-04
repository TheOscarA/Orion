"""
Orion's wishlist: things you asked for that he can't do yet.

He notes them in memory/wishlist.md — one line each, with the date — so the
next time you work on him, that's the list of what's worth building.
Ask "what's on your wishlist?" to hear it; edit or clear the file any time.

Two ways something lands on it:
  • the router reached for a skill that doesn't exist (e.g. cmd_set_lights)
  • a request got a "can't do that" reply
"""
import re
from datetime import date
from difflib import SequenceMatcher

import helpers.memory_control as memory_control
import helpers.skill_builder as skill_builder
from orion import skill, after_request, say, speak, show_card, request, stop_event

WISHLIST = memory_control.MEMORY_DIR / "wishlist.md"

_HEADER = ("# Orion — wishlist\n"
           "# Things sir asked for that Orion couldn't do yet. Build them as skills\n"
           "# (see skills/README.md), then delete the line.\n\n")

_A_REQUEST = re.compile(
    r"^(?:\w+,? )?(?:can you|could you|would you|will you|please|i want you to|i need you to|"
    r"i'd like you to|go and|open|play|send|turn|set|make|book|order|call|text|message|show|find|"
    r"switch|change|create|delete|move|download|install|buy|start|stop|lock|record|take|connect|"
    r"read|write|email|dim|brighten|mute|unmute|close|put|schedule|remind|translate|track|check)\b",
    re.I)
_CANT = re.compile(r"\b(?:can't|cannot|can not|unable to|not able to|don't have (?:the ability|access|a way)|"
                   r"no way (?:for me )?to|beyond (?:my|what i)|not something i can|i'm not able)\b", re.I)
_REFUSAL = re.compile(r"\b(?:can't|cannot|won't) (?:help|assist) with\b|\bnot (?:appropriate|safe)\b", re.I)


def _items() -> list[str]:
    try:
        return [l[2:].strip() for l in WISHLIST.read_text(encoding="utf-8").splitlines() if l.startswith("- ")]
    except FileNotFoundError:
        return []


def _wish_text(item: str) -> str:
    return re.sub(r"^\[\d{4}-\d{2}-\d{2}\]\s*", "", item).split("  (")[0]


def add_wish(asked: str, note: str = "") -> bool:
    """Add to the wishlist (unless something very similar is already there)."""
    asked = asked.strip()
    if any(SequenceMatcher(None, asked.lower(), _wish_text(i).lower()).ratio() > 0.8 for i in _items()):
        return False
    memory_control.MEMORY_DIR.mkdir(exist_ok=True)
    if not WISHLIST.exists():
        WISHLIST.write_text(_HEADER, encoding="utf-8")
    with WISHLIST.open("a", encoding="utf-8") as f:
        f.write(f"- [{date.today().isoformat()}] {asked}{f'  ({note})' if note else ''}\n")
    print(f"[Wishlist] Added: {asked}")
    return True


@after_request
def _note_what_he_couldnt_do(user_input: str, calls: list[dict]):
    if stop_event.is_set():
        return
    if request.wish:                                   # the router wanted a skill that doesn't exist
        added = add_wish(user_input, f"wanted {', '.join(request.wish)}")
        did_something = any(c["function"] != "cmd_chat" for c in calls)
        offer = skill_builder.offer(user_input, request.source)
        if added and did_something and not any(c["function"] == "cmd_chat" for c in calls):
            speak("I couldn't do all of that, sir. I've added the rest to my wishlist.")
        if offer:
            speak(offer)
        return
    if any(c["function"] != "cmd_chat" for c in calls):
        return
    reply = " ".join(request.reply_log or [])
    if _A_REQUEST.search(user_input.strip()) and _CANT.search(reply) and not _REFUSAL.search(reply):
        added = add_wish(user_input, "said he couldn't")
        offer = skill_builder.offer(user_input, request.source)
        if added and not offer:
            speak("I've added that to my wishlist, sir.")
        if offer:
            speak(offer)


@skill(group="orion", description="""
    Read out Orion's wishlist — things sir asked for that Orion can't do yet.
    e.g. "what's on your wishlist", "what can't you do yet"
    """, fast=[r"(?:what(?:'s| is) on |read (?:me )?|show (?:me )?|open )?(?:your |the |my )?wish ?list"
               r"|what can(?:'t| not)? you do yet|what can't you do"])
def cmd_wishlist():
    items = [_wish_text(i) for i in _items()]
    if not items:
        say("My wishlist is empty, sir. Ask me for things and I'll note anything I can't do yet.")
        return
    show_card(f"Wishlist · {len(items)}", items[-10:])
    latest = items[-3:]
    say(f"There are {len(items)} things on my wishlist, sir. The latest: " + "; ".join(latest) + ".")
