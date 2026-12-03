"""Countdown timers."""
import re

from orion import skill, say, ui_update_timers
from helpers.timer_control import set_timer, cancel_timer, list_timers, get_all_timers, parse_duration

# Swapping out a timer ("replace") needs a change-of-mind word
_REPLACE_WORDS = r"actually|instead|change|make it|no,|switch|rather"


def _check_replace(args: dict, said: str) -> dict:
    if str(args.get("replace")).lower() == "true" and not re.search(_REPLACE_WORDS, said):
        print("[Dispatch] Not replacing a timer — you didn't ask to change one")
        args["replace"] = False
    return args


@skill(group="timers", description="""
    Start a countdown timer. Speaks aloud when it finishes.
    replace — true when CHANGING a timer that was just set ("actually make it 15"),
              so the old one is cancelled instead of running two.
    duration — natural language e.g. "25 minutes", "1 hour 30 minutes"
    label    — optional name e.g. "pasta", "workout"
    USE THIS for any reminder phrased as a relative time — "in X minutes/hours".
    e.g. "remind me in 4 minutes", "alert me in half an hour",
        "set a 10 minute timer", "timer for 25 minutes called pomodoro"
    The key signal is 'in X minutes/hours' — that is a timer, NOT a calendar reminder.
    """, check=_check_replace)
def cmd_set_timer(duration: str, label: str = "Timer", replace: bool = False):
    seconds = parse_duration(duration)
    if not seconds or seconds <= 0:
        say(f"I could not understand the duration '{duration}', sir.")
        return
    if replace in (True, "true", "True"):
        cancel_timer(label)          # "actually make it 15" — swap the old one out
    say(set_timer(label, seconds))
    ui_update_timers(get_all_timers())


@skill(group="timers", description="""
    Cancel a running timer by name.
    e.g. "cancel the pasta timer"
    """, needs_words=r"cancel|stop|remove|delete|kill|get rid|never ?mind|forget|scrap|actually|instead|change|make it")
def cmd_cancel_timer(label: str = "Timer"):
    say(cancel_timer(label))
    ui_update_timers(get_all_timers())


@skill(group="timers", description="""
    Read out all active timers and their remaining time.
    e.g. "how long is left on my timers"
    """, fast=[r"(?:list|what are|read)(?: me)? (?:my |the )?timers|how (?:long|much time) is left(?: on (?:my|the) timers?)?"])
def cmd_list_timers():
    say(list_timers())
