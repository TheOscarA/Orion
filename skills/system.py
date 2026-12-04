"""Volume, brightness, screenshots, diagnostics, shutdown/restart, windows."""
import os
import re
import time
from datetime import datetime
from pathlib import Path

import psutil
import pyautogui

from orion import skill, say, speak, show_widget, remember_exchange
from orion import request as current_request
from helpers.volume_control import set_volume, get_volume
from helpers.brightness_control import set_brightness, get_brightness
from helpers.system_control import shutdown, restart

ORION_DIR = Path(__file__).resolve().parent.parent


def _level(m):
    return {"level": int(m.group("n"))}


def _adjust(kind: str, level, change, get_fn, set_fn):
    """
    Shared logic for volume/brightness: an exact level ("set it to 60")
    or a change relative to now ("a bit louder" = +10).
    """
    try:
        if change not in (None, ""):
            current = get_fn()
            target  = current + int(float(change))
        else:
            target = int(float(level))
    except (ValueError, TypeError) as e:
        print(f"[{kind}] Bad value level={level!r} change={change!r}: {e}")
        speak(f"I didn't catch how much to change the {kind}, sir.")
        return
    target = max(0, min(100, target))
    set_fn(target)
    say(f"{kind.capitalize()} at {target} percent.")


@skill(group="system", description="""
    Set system volume. Give EITHER level (exact, 0-100) OR change (relative to now).
    Exact:    "volume to 60" -> {"level": 60}
    Relative: "a bit louder" / "turn it up" -> {"change": 10}
              "quieter" / "turn it down a bit" -> {"change": -10}
              "a lot louder" -> {"change": 25}
              "bit more" after a volume change -> same direction again
    NEVER guess a level for a relative request — use change.
    """, fast=[(r"(?:(?:set|turn|change|put) )?(?:the )?volume(?: up| down)?(?: to| at)? (?P<n>\d{1,3})(?: percent)?", _level)])
def cmd_volume(level: int = None, change: int = None):
    _adjust("volume", level, change,
            get_fn=lambda: round(get_volume() * 100),
            set_fn=lambda v: set_volume(v / 100.0))


@skill(group="system", description="""
    Set screen brightness, same rules as volume.
    "brightness to 50" -> {"level": 50}, "dim the screen" -> {"change": -20},
    "brighter" -> {"change": 20}
    """, fast=[(r"(?:(?:set|turn|change|put) )?(?:the )?(?:screen )?brightness(?: up| down)?(?: to| at)? (?P<n>\d{1,3})(?: percent)?", _level)])
def cmd_brightness(level: int = None, change: int = None):
    _adjust("brightness", level, change, get_fn=get_brightness, set_fn=set_brightness)


_TO_PHONE = r"\b(?:send|text|message)\b.*\b(?:me|phone|mobile|telegram)\b|\bto my (?:phone|mobile)\b"


@skill(group="system", description="""
    Take a screenshot and save it. If sir asks from his phone, or asks for it to be
    sent to him ("send me a screenshot"), it's sent to his phone too.
    e.g. "take a screenshot", "send me a screenshot", "screenshot to my phone"
    """, fast=[r"(?:take |grab |send me |send )?(?:a |me a )?screenshot(?: to (?:my )?(?:phone|mobile))?"])
def cmd_screenshot():
    from PIL import ImageGrab                          # pip install pillow
    folder = ORION_DIR / "screenshots"
    os.makedirs(folder, exist_ok=True)
    ts   = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = folder / f"screenshot_{ts}.png"
    shot = ImageGrab.grab(all_screens=True)            # every monitor
    shot.save(path)

    wanted_on_phone = current_request.source == "phone" or \
        re.search(_TO_PHONE, current_request.user_input or "", re.I)
    if not wanted_on_phone:
        say("Screenshot taken and saved.")
        return
    from helpers import phone_link
    small = folder / f"screenshot_{ts}_phone.jpg"      # a smaller copy for the phone
    shot.convert("RGB").save(small, "JPEG", quality=85)
    sent = phone_link.send_photo(small, caption=f"Screenshot · {datetime.now():%H:%M}")
    try:
        small.unlink()
    except OSError:
        pass
    if sent:
        say("Screenshot sent to your phone, sir.")
    elif not phone_link.paired():
        say("Screenshot saved, sir, but your phone link isn't set up, so I couldn't send it.")
    else:
        say("Screenshot saved, sir, but I couldn't send it to your phone.")


@skill(group="system", description="""
    Report CPU, memory, and battery status and show a diagnostics widget.
    e.g. "run diagnostics", "how is the system doing", "check cpu"
    """, fast=[r"(?:run )?(?:system )?diagnostics|system (?:stats|status)|check (?:the )?system"])
def cmd_system_stats():
    cpu     = psutil.cpu_percent(interval=1)
    mem     = psutil.virtual_memory().percent
    bat     = psutil.sensors_battery()
    bat_pct = bat.percent if bat else 0.0
    bat_str = (
        f"{bat.percent:.0f}%, {'plugged in' if bat.power_plugged else 'on battery'}"
        if bat else "no battery detected"
    )
    msg = (f"CPU is at {cpu:.0f} percent. "
           f"Memory is at {mem:.0f} percent. "
           f"Battery is at {bat_str}.")
    show_widget("sysdiag", {"cpu": cpu, "mem": mem, "bat": bat_pct, "bat_str": bat_str})
    say(msg)
    remember_exchange("What are the system stats?", msg)


@skill(group="system", description="Shut down the computer.",
       needs_words=r"shut ?down|turn off|power off|switch off")
def cmd_shutdown():
    say("Shutting down in 10 seconds, sir.")
    time.sleep(10)
    speak("Shutting down. It was a pleasure, sir.")
    shutdown()


@skill(group="system", description="Restart the computer.", needs_words=r"restart|reboot")
def cmd_restart_system():
    say("Restarting the system, sir.")
    restart()


@skill(group="system", description="Open Windows Task View to show all open windows.",
       fast=[r"show (?:me )?(?:all )?(?:my )?(?:the )?(?:open )?windows"])
def cmd_show_windows():
    say("Displaying windows, sir.")
    pyautogui.hotkey("win", "tab")
