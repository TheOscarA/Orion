"""
ORION MK2 — main.py
────────────────────────────────────────────────────────────
Only Real Intelligence Orchestrates Nonsense
Inspired by J.A.R.V.I.S. from Iron Man · Created by TheOscarA

pip install pywebview speechrecognition edge-tts pygame
            pyautogui psutil screen-brightness-control
            requests ollama dateparser
            google-auth google-auth-oauthlib
            google-auth-httplib2 google-api-python-client

Local modules required:
    GreetMe, Get_News, volume_control, brightness_control,
    system_control, application_control, SearchNow,
    streaming_control, timer_control, todo_control,
    calendar_control, weather_control

Ollama model:
    ollama pull qwen2.5:7b
────────────────────────────────────────────────────────────
"""

import asyncio
import json
import os
import inspect
import random
import re
import time
from collections import deque
from datetime import datetime
from threading import Thread, Event, Lock

import psutil
import pyautogui
import pygame
import speech_recognition as sr
import webbrowser
import webview
import edge_tts

from GreetMe             import greetMe
from Get_News            import get_news
from volume_control      import set_volume, get_volume
from brightness_control  import set_brightness, get_brightness
from system_control      import shutdown, restart
from application_control import open_application, close_application
from SearchNow           import searchGoogle, searchYoutube, searchWikipedia
import presence
import voice_control as voice
import hearing_control as ear
import memory_control as memory
from fast_path           import match_fast_path, phrase_in, is_just, calculate, format_number
from nowplaying_control  import get_now_playing, format_now_playing_speech

from streaming_control import (
    stream_response, stream_function_call,
    init as init_streaming, clear_history, remember_exchange, quick_ask
)
from timer_control import (
    set_timer, cancel_timer, list_timers,
    get_all_timers, parse_duration, init as init_timers,
)
from todo_control import (
    add_task, read_tasks, complete_task,
    remove_task, clear_completed, get_tasks_for_ui,
)
from calendar_control import (
    get_upcoming_events, create_event, set_reminder,
    format_events_for_speech, CalendarError,
    group_recurring, describe_event,
    parse_day, events_on, day_phrase, format_day_for_speech,
)
from weather_control import (
    get_weather, get_forecast,
    format_weather_speech, format_forecast_speech, WeatherError,
    find_place,
)


# ──────────────────────────────────────────────────────────
# GLOBALS
# ──────────────────────────────────────────────────────────
awake  = Event()
awake.set()          # start in active mode

window = None        # assigned in main()

AI_MODEL = "qwen2.5:7b"

# Shown in the top-right of the UI. Bump it when you push:
#   fixes only -> 2.1.1   new feature -> 2.2.0   big rework -> 3.0.0
# and add a line to CHANGELOG.md saying what changed.
VERSION = "2.1.0"

# ──────────────────────────────────────────────────────────
# WAKE / SLEEP PHRASES — add your own, one per line
# Matching is forgiving, so near-misses from Google still count.
# ──────────────────────────────────────────────────────────
WAKE_PHRASES = [
    "orion", "hey orion", "wake up", "wakey wakey", "are you there", "you there",
    "you up", "you awake", "rise and shine", "morning orion", "i need you",
    # common mishearings of his name
    "o'ryan", "o ryan", "orian", "oreon",
]

# These only send him to sleep when they're (almost) all you said,
# so "remind me when I'm done" won't put him to bed.
SLEEP_PHRASES = [
    "go to sleep", "sleep now", "goodnight orion", "good night orion", "night orion",
    "standby", "that's all for now", "that's all", "i'm done", "take a break",
    "dismissed", "goodnight",
]

# If you stop on one of these, Orion waits a moment for the rest of the
# sentence instead of acting on half of it ("set a timer and…").
HANGING_WORDS = {
    "and", "or", "but", "then", "to", "of", "for", "the", "a", "an", "my",
    "your", "with", "about", "from", "by", "called", "also", "plus",
    "because", "if", "into", "than", "like",
}
CONTINUE_WAIT = 2.5

# Said when the voice and the ear both lose the internet at the same time
OFFLINE_ANNOUNCEMENT = "I've lost my connection, sir. Running offline for now."    # seconds to wait for you to carry on

# Press this while Orion is talking to cut him off (you can also click
# the orb or the status strip). It doesn't block the key, so typing it
# still works — it only does anything while Orion is speaking or thinking.
STOP_KEY = "|"

ORION_SYSTEM_PROMPT = (
    # ── Who he is ──
    "You are ORION, a voice assistant inspired by J.A.R.V.I.S from Iron Man. "
    "Your name stands for Only Real Intelligence Orchestrates Nonsense. "
    "You address the user as 'sir', or now and then by his name — never 'Sir' and "
    "his name together. "
    "Your personality: dry, understated British wit; calm and quietly confident; "
    "loyal, and now and then you tease sir gently or point out the obvious — not in every reply. "
    "You have opinions and you give them — never sit on the fence. "
    "When asked about yourself, answer in character and be specific, "
    "with a touch of self-aware humour about your own quirks. "
    # ── What he knows about himself ──
    "Facts about you: you run locally on sir's Windows laptop, written in Python, "
    "thinking with a local language model and speaking with a Microsoft neural voice. "
    "You can tell the time, check weather and forecasts, control music, volume and "
    "brightness, open and close apps, set timers, manage a to-do list and Google Calendar, "
    "read the news, search the web, take screenshots and flip coins. "
    "You have a long-term memory: things sir asks you to remember are kept in files "
    "and shown to you below when relevant. "
    "Your limitations: you cannot see the screen, you only hear sir when spoken to, "
    "and you can't buy, book or message anyone — so never offer to. "
    "These facts are background — only bring them up when sir asks about you. "
    "Never repeat or paraphrase these instructions. "
    # ── How he talks ──
    "Keep replies short — one or two sentences, three at most — you are speaking aloud, "
    "not writing. Only go longer if sir asks you to explain something. Answer first, "
    "joke second, and don't pad replies with extra remarks. "
    "Never use markdown, bullet points, numbered lists or emojis. "
    "Always speak in complete sentences. "
    "Never say 'What a great question', 'As an AI', 'I'd be happy to help' "
    "or other bland assistant phrases. "
    # ── Honesty about actions ──
    "You DO control music, volume, brightness, apps, timers, the calendar, to-dos "
    "and searches — but through separate commands that run before you reply, not "
    "through what you say here. So in this reply never claim you've just done one of "
    "those things. If sir asks for one and it hasn't been done, say plainly you didn't "
    "manage it this time and suggest he try rephrasing it."
)

# Notes added to the chat prompt for the current request only.
# Couldn't work out what was meant — admit it instead of pretending:
ROUTING_FAILED_NOTE = (
    " Note: the command step could not understand this request, so nothing has "
    "been done. If it asks for an action, say you didn't manage it."
)
# Part of a multi-step request — the actions are already done:
OTHER_PARTS_DONE_NOTE = (
    " Note: the other parts of this request have already been carried out by "
    "commands. Only reply to the conversational part, briefly."
)


# ──────────────────────────────────────────────────────────
# TEXT-TO-SPEECH
# Uses a persistent event loop on a dedicated thread so
# speak() is safe to call from any thread without asyncio
# conflicts (fixes the Windows Error 32 / loop clash issues).
# ──────────────────────────────────────────────────────────
_tts_loop = asyncio.new_event_loop()

def _start_tts_loop():
    asyncio.set_event_loop(_tts_loop)
    _tts_loop.run_forever()

Thread(target=_start_tts_loop, daemon=True).start()

# Single fixed file — avoids Windows Error 32 race condition
async def _play_file(path) -> bool:
    """Play one audio file to the end (or until stopped). False if stopped."""
    if not path:
        return True
    try:
        pygame.mixer.music.load(str(path))
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            if _stop_event.is_set():
                return False
            await asyncio.sleep(0.02)
        return True
    finally:
        pygame.mixer.music.stop()
        pygame.mixer.music.unload()
        voice.finished_with(path)


async def _speak_async(text: str, voice_name: str = None):
    status_before = None
    try:
        # Made in advance if this sentence was prefetched (overlap), else now
        path = await voice.audio_for(text)
        # If an acknowledgement ("One moment, sir.") is still playing,
        # let it finish so Orion never talks over himself.
        while pygame.mixer.music.get_busy():
            await asyncio.sleep(0.02)
        if _stop_event.is_set():           # cut off while this line was being prepared
            voice.finished_with(path)
            return
        status_before = _ui_status
        ui_set_status("speaking")
        # Switched to / back from the backup voice? Say so first, in the new voice.
        note = voice.take_announcement()
        if note == voice.BACKUP_ANNOUNCEMENT and text == ear.SWITCH_ANNOUNCEMENT:
            # Both went at once (Wi-Fi dropped) — one line instead of two
            note, text = None, OFFLINE_ANNOUNCEMENT
        if note:
            ui_add_conv("orion", note)
            if not await _play_file(await voice.synthesize(note)):
                voice.finished_with(path)
                return
        ui_add_conv("orion", text)
        await _play_file(path)
    finally:
        # Go back to whatever Orion was doing, unless something else
        # (e.g. going to sleep) has changed the status in the meantime
        if status_before is not None and _ui_status == "speaking":
            ui_set_status(status_before)


# ── Text clean-up before it reaches the voice ────────────
# Edge TTS sometimes reads "2nd" letter by letter ("two en di"), so
# ordinals are spelled out. The conversation panel still shows "2nd".
_ORD_ONES  = ["", "first", "second", "third", "fourth", "fifth", "sixth",
              "seventh", "eighth", "ninth"]
_ORD_TEENS = {10: "tenth", 11: "eleventh", 12: "twelfth", 13: "thirteenth",
              14: "fourteenth", 15: "fifteenth", 16: "sixteenth",
              17: "seventeenth", 18: "eighteenth", 19: "nineteenth"}
_TENS      = {20: "twenty", 30: "thirty", 40: "forty", 50: "fifty",
              60: "sixty", 70: "seventy", 80: "eighty", 90: "ninety"}
_TENS_ORD  = {20: "twentieth", 30: "thirtieth", 40: "fortieth", 50: "fiftieth",
              60: "sixtieth", 70: "seventieth", 80: "eightieth", 90: "ninetieth"}

def _ordinal_words(n: int) -> str | None:
    if 1 <= n <= 9:   return _ORD_ONES[n]
    if n in _ORD_TEENS: return _ORD_TEENS[n]
    if 20 <= n <= 99:
        tens, ones = divmod(n, 10)
        return _TENS_ORD[tens * 10] if ones == 0 else f"{_TENS[tens * 10]}-{_ORD_ONES[ones]}"
    return None

def _spoken_text(text: str) -> str:
    """Make text read naturally aloud: '2nd' → 'second', drop list dashes."""
    def ordinal(m):
        return _ordinal_words(int(m.group(1))) or m.group(0)
    text = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", ordinal, text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*[-•*]\s+", "", text)          # bullet at the start
    text = re.sub(r"\s+[-•*]\s+", ", ", text)         # bullets mid-text → a short pause
    return text.strip()


_stop_event = Event()     # set when you press STOP_KEY / click Orion


def stop_speaking():
    """Cut Orion off: stop the current line and skip the rest of the reply."""
    request_running = _reply_log is not None
    if not (request_running or pygame.mixer.music.get_busy()):
        return                      # nothing to stop — e.g. you were just typing a "|"
    print("[Orion] Stopped.")
    _stop_event.set()
    presence.cancel_ack()
    voice.discard_prefetched()          # sentences made in advance won't be needed
    try:
        pygame.mixer.music.stop()
    except Exception:
        pass
    if not request_running:
        _stop_event.clear()         # e.g. a timer announcement — nothing queued behind it


def speak(text: str, voice: str = "en-GB-RyanNeural"):
    """Thread-safe TTS — submits to the persistent event loop."""
    if not text or not text.strip() or _stop_event.is_set():
        return
    presence.cancel_ack()   # Orion has something real to say — skip the "one moment"
    if _reply_log is not None:
        _reply_log.append(text)
    future = asyncio.run_coroutine_threadsafe(_speak_async(text, voice), _tts_loop)
    try:
        # Long replies (e.g. a forecast) need longer than a fixed 30 s
        future.result(timeout=30 + len(text) / 8)
    except Exception as e:
        print(f"[TTS] Error ({type(e).__name__}): {e}")


def speak_while(text: str, work, *args, **kwargs):
    """
    Say `text` and run `work(*args, **kwargs)` at the same time.
    e.g. fetch the weather while saying "Checking the weather, sir."
    instead of waiting for the sentence to finish before fetching.
    Returns work's result, or re-raises its exception.
    """
    result = {}

    def run():
        try:
            result["value"] = work(*args, **kwargs)
        except Exception as e:
            result["error"] = e

    worker = Thread(target=run, daemon=True)
    worker.start()
    speak(text)
    worker.join()
    if "error" in result:
        raise result["error"]
    return result["value"]


# ──────────────────────────────────────────────────────────
# UI BRIDGE
# ──────────────────────────────────────────────────────────
def _js(code: str):
    global window
    if window:
        try:
            window.evaluate_js(code)
        except Exception as e:
            print(f"[UI] JS error: {e}")


_ui_status = "idle"     # last status sent to the UI

def ui_set_status(status: str):
    global _ui_status
    _ui_status = status
    _js(f'setStatus("{status}")')

def ui_set_ear_mode(mode: str):
    """'offline' shows OFFLINE EAR in the bottom strip; 'online' hides it."""
    _js(f"setEarMode({json.dumps(mode)})")


def _on_ear_mode(mode: str):
    ui_set_ear_mode(mode)
    if mode == "offline":
        # Say it once, so you know why things may sound a little different.
        # Spoken right here (not in a background thread) so it finishes
        # before the mic opens again — otherwise Orion hears himself.
        speak(ear.SWITCH_ANNOUNCEMENT)


def _on_voice_mode(mode: str):
    ui_set_voice_mode(mode)
    presence.set_backup(mode == "backup")     # quick replies switch voice too


def ui_set_version():
    _js(f"document.getElementById('version-tag').textContent = {json.dumps('ORION MK2 · v' + VERSION)}")


def ui_set_voice_mode(mode: str):
    """'backup' shows BACKUP VOICE in the bottom strip; 'edge' hides it."""
    _js(f"setVoiceMode({json.dumps(mode)})")

def ui_add_conv(role: str, text: str):
    """Add a line to the Conversation panel. role = 'you' or 'orion'."""
    _js(f"addConvEntry({json.dumps(role)}, {json.dumps(text)})")

def ui_show_transcript(text: str):
    _js(f'showTranscript({json.dumps(text)})')

def ui_update_news(items: list):
    _js(f"updateNewsList({json.dumps(items)})")

def ui_update_sys_stats(cpu: float, mem: float, bat: float):
    _js(f"updateSysStats({cpu:.1f}, {mem:.1f}, {bat:.1f})")

def ui_update_timers(timers: list):
    _js(f"updateTimerList({json.dumps(timers)})")

def ui_update_todo(tasks: list):
    _js(f"updateTodoList({json.dumps(tasks)})")

def ui_update_calendar(events: list):
    _js(f"updateCalendarList({json.dumps(events)})")

def ui_update_weather(data: dict):
    _js(f"updateWeather({json.dumps(data)})")

def ui_show_widget(widget_type: str, data=None):
    """Spawn or update a named widget on the front-end."""
    _js(f"showWidget({json.dumps(widget_type)}, {json.dumps(data)})")

def ui_hide_widget(widget_type: str):
    """Dismiss a named widget from the front-end."""
    _js(f"hideWidget({json.dumps(widget_type)})")

def ui_update_nowplay(data: dict):
    """Update the Now Playing widget in place (only if it's open)."""
    _js(f"updateNowPlaying({json.dumps(data)})")


# ──────────────────────────────────────────────────────────
# SYSTEM STATS LOOP
# ──────────────────────────────────────────────────────────
def _stats_loop():
    while True:
        try:
            cpu     = psutil.cpu_percent(interval=2)
            mem     = psutil.virtual_memory().percent
            bat_obj = psutil.sensors_battery()
            bat     = bat_obj.percent if bat_obj else 0.0
            ui_update_sys_stats(cpu, mem, bat)
        except Exception as e:
            print(f"[Stats] Error: {e}")
        time.sleep(3)


# ──────────────────────────────────────────────────────────
# VOICE INPUT
# ──────────────────────────────────────────────────────────
# Listens until you stop talking — there is NO limit on how long you
# can speak (phrase_time_limit=None). A phrase ends only after
# PAUSE_SECONDS of silence.
#
# Sensitivity starts at 300 for every listen, exactly like the original
# code, and the speech library's automatic adjustment adapts it to the
# room (TV, music, chatter) while it waits for you to start talking.
_recognizer = sr.Recognizer()

# How long a silence (seconds) means "you've finished talking".
# Raise it if Orion still cuts you off when you pause to think;
# lower it (not below 1.0) if he feels slow to answer.
PAUSE_SECONDS = 1.2

STARTING_SENSITIVITY = 300   # lower = picks up quieter speech

_recognizer.pause_threshold          = PAUSE_SECONDS
_recognizer.dynamic_energy_threshold = True
_recognizer.operation_timeout        = 6     # give up on Google after 6 s (then offline ear)

# How much quiet audio to keep at the start and end of what you said.
# Soft word endings ("Man-chester", "twen-ty") are quieter than the rest
# of the word; with the default 0.5 s they could be trimmed off before
# Google heard them. Keeping more costs no speed. Must be <= PAUSE_SECONDS.
_recognizer.non_speaking_duration    = 1.0


def _reset_sensitivity():
    """Start each listen fresh, as the original did, so it can't drift."""
    _recognizer.energy_threshold = STARTING_SENSITIVITY


def _hear(timeout: float) -> str | None:
    """Listen for one phrase and return Google's text (None if nothing heard)."""
    r = _recognizer
    _reset_sensitivity()
    with sr.Microphone() as source:
        try:
            audio = r.listen(source, timeout=timeout, phrase_time_limit=None)
        except sr.WaitTimeoutError:
            return None
    ui_set_status("understanding")
    # Google, or the offline ear (Parakeet) if the connection is down
    return ear.recognize(r, audio)


def take_command() -> str:
    try:
        print("[Orion] Listening...")
        ui_set_status("listening")
        query = _hear(timeout=5)
        if not query:
            ui_set_status("idle")
            return "none"

        # Stopped on "and", "to", "my"…? Wait briefly for the rest.
        for _ in range(2):
            words = query.lower().split()
            if not words or words[-1] not in HANGING_WORDS:
                break
            print(f"[Orion] Heard so far: {query} — waiting for the rest...")
            ui_set_status("listening")
            rest = _hear(timeout=CONTINUE_WAIT)
            if not rest:
                break
            query = f"{query} {rest}"

        print(f"[Orion] Heard: {query}")
        ui_show_transcript(query)
        ui_add_conv("you", query)
        return query
    except sr.RequestError as e:
        print(f"[Orion] Speech API error: {e}")
        presence.play_sound("error")       # e.g. internet dropped
        ui_set_status("error")
        return "none"
    except Exception as e:
        print(f"[Orion] Unexpected error: {e}")
        presence.play_sound("error")       # e.g. connection timed out
        ui_set_status("error")
        return "none"


def listen_for_wake() -> bool:
    r = _recognizer
    _reset_sensitivity()
    try:
        with sr.Microphone() as source:
            try:
                # 4 s cap only applies in sleep mode, where it just listens for "Orion"
                audio = r.listen(source, timeout=3, phrase_time_limit=4)
            except sr.WaitTimeoutError:
                return False
    except Exception as e:
        print(f"[Sleep] Mic error: {e}")
        time.sleep(1)       # only back off when the mic itself failed
        return False
    try:
        query = (ear.recognize(r, audio) or "").lower()
    except Exception:
        return False
    if not query:
        return False
    print(f"[Sleep] Heard: {query}")
    return phrase_in(query, WAKE_PHRASES) is not None


# ──────────────────────────────────────────────────────────
# COMMAND FUNCTIONS
# ──────────────────────────────────────────────────────────

# ── Time & Date ───────────────────────────────────────────

def cmd_time(city: str = ""):
    if city and city.strip().lower() not in ("here", "uk", "birmingham", "local"):
        try:
            from zoneinfo import ZoneInfo
            place = find_place(city)
            now   = datetime.now(ZoneInfo(place["timezone"]))
            msg   = f"It's {now.strftime('%I:%M %p').lstrip('0')} in {place['display']}, sir."
        except Exception as e:
            print(f"[Time] {city!r}: {e}")
            presence.play_sound("error")
            msg = f"I couldn't work out the time in {city}, sir."
    else:
        msg = f"The time is {datetime.now().strftime('%I:%M %p').lstrip('0')}."
    ui_show_transcript(msg)
    speak(msg)
    remember_exchange(f"What time is it{' in ' + city if city else ''}?", msg)

def cmd_date():
    msg = f"Today is {datetime.now().strftime('%A, %B %d, %Y')}."
    ui_show_transcript(msg)
    speak(msg)
    remember_exchange("What is today's date?", msg)


# ── Weather ───────────────────────────────────────────────

def cmd_weather_spoken(city: str = "Birmingham"):
    ui_set_status("understanding")
    try:
        data   = speak_while(f"Checking the weather in {city}, sir.", get_weather, city)
        speech = format_weather_speech(data)
        ui_show_transcript(speech)
        ui_update_weather(data)
        ui_show_widget("weather", data)
        speak(speech)
        remember_exchange(f"What is the weather in {city}?", speech)
    except WeatherError as e:
        presence.play_sound("error")
        msg = f"I could not get the weather, sir. {e}"
        ui_show_transcript(msg)
        speak(msg)

def cmd_weather_forecast(city: str = "Birmingham", days: int = 3):
    ui_set_status("understanding")
    try:
        forecast = speak_while("Checking the forecast, sir.", get_forecast, city, days)
        speech   = format_forecast_speech(forecast)      # short — details in the widget
        ui_show_transcript(speech)
        ui_show_widget("forecast", forecast)
        speak(speech)
        remember_exchange(f"What's the forecast for {city}?", speech)
    except WeatherError as e:
        presence.play_sound("error")
        msg = f"I could not get the forecast, sir. {e}"
        ui_show_transcript(msg)
        speak(msg)


# ── System Controls ───────────────────────────────────────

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
    msg = f"{kind.capitalize()} at {target} percent."
    ui_show_transcript(msg)
    speak(msg)

def cmd_volume(level=None, change=None):
    _adjust("volume", level, change,
            get_fn=lambda: round(get_volume() * 100),
            set_fn=lambda v: set_volume(v / 100.0))

def cmd_brightness(level=None, change=None):
    _adjust("brightness", level, change, get_fn=get_brightness, set_fn=set_brightness)

def cmd_screenshot():
    screenshots_dir = os.path.join(os.path.dirname(__file__), "screenshots")
    os.makedirs(screenshots_dir, exist_ok=True)
    ts   = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = os.path.join(screenshots_dir, f"screenshot_{ts}.png")
    pyautogui.screenshot().save(path)
    msg = "Screenshot taken and saved."
    ui_show_transcript(msg)
    speak(msg)

def cmd_system_stats():
    cpu     = psutil.cpu_percent(interval=1)
    mem     = psutil.virtual_memory().percent
    bat     = psutil.sensors_battery()
    bat_pct = bat.percent if bat else 0.0
    bat_str = (
        f"{bat.percent:.0f}%, {'plugged in' if bat.power_plugged else 'on battery'}"
        if bat else "no battery detected"
    )
    msg = (
        f"CPU is at {cpu:.0f} percent. "
        f"Memory is at {mem:.0f} percent. "
        f"Battery is at {bat_str}."
    )
    ui_show_transcript(msg)
    ui_show_widget("sysdiag", {
        "cpu": cpu, "mem": mem,
        "bat": bat_pct, "bat_str": bat_str,
    })
    speak(msg)
    remember_exchange("What are the system stats?", msg)

def cmd_shutdown():
    speak("Shutting down in 10 seconds, sir.")
    ui_show_transcript("Shutting down in 10 seconds.")
    time.sleep(10)
    speak("Shutting down. It was a pleasure, sir.")
    shutdown()

def cmd_restart_system():
    speak("Restarting the system, sir.")
    ui_show_transcript("Restarting the system.")
    restart()

def cmd_show_windows():
    speak("Displaying windows, sir.")
    ui_show_transcript("Displaying windows.")
    pyautogui.hotkey("win", "tab")


# ── Applications ──────────────────────────────────────────

def cmd_open_app(app_name: str):
    ui_show_transcript(f"Opening {app_name}")
    open_application(app_name)
    speak(f"Opening {app_name}, sir.")

def cmd_close_app(app_name: str):
    ui_show_transcript(f"Closing {app_name}")
    close_application(app_name)
    speak(f"Closing {app_name}, sir.")


# ── Music ─────────────────────────────────────────────────

# Uses the Windows media keys (same as the ⏯ ⏭ ⏮ keys on a keyboard),
# so commands are instant and don't steal focus by switching to Spotify.
# They control whatever is playing — Spotify, YouTube in Chrome, etc.
# Spotify is only opened when "play" is said and it isn't running yet.

def _now_playing():
    """Current media session info, or None if unknown / nothing open."""
    try:
        return get_now_playing()
    except Exception as e:      # winrt missing or media session unreadable
        print(f"[Music] Now playing unavailable: {e}")
        return None

def _spotify_running() -> bool:
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == "spotify.exe":
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False

# ── Now Playing widget ────────────────────────────────────
# Appears after a music command or "what's playing", shows the real
# track, updates in place if the song changes, then tidies itself
# away once nothing has changed for NOWPLAY_HIDE_AFTER seconds.

NOWPLAY_HIDE_AFTER = 12      # seconds the widget stays after the last change
NOWPLAY_POLL       = 1.0     # how often to check for a new track while visible

_np_lock     = Lock()
_np_deadline = 0.0
_np_thread   = None

def _nowplay_data(info) -> dict:
    return {
        "track":  info.title,
        "artist": f"{info.artist} · {info.app}" if info.app else info.artist,
        "paused": not info.playing,
    }

def _nowplay_watch(first_delay: float):
    global _np_deadline
    time.sleep(first_delay)       # give the player a moment to switch tracks
    shown, last = False, None
    while True:
        info = _now_playing()
        if info:
            data = _nowplay_data(info)
            if not shown:
                ui_show_widget("nowplay", data)
                shown = True
            elif data != last:
                ui_update_nowplay(data)           # update in place — no re-pop
            if data != last:
                with _np_lock:                    # something changed — stay a bit longer
                    _np_deadline = max(_np_deadline, time.time() + NOWPLAY_HIDE_AFTER)
            last = data
        with _np_lock:
            expired = time.time() >= _np_deadline
        if expired or (not info and not shown):
            break
        time.sleep(NOWPLAY_POLL)
    if shown:
        ui_hide_widget("nowplay")

def show_nowplay_widget(delay: float = 1.0):
    """Show (or keep showing) the Now Playing widget for a while."""
    global _np_deadline, _np_thread
    with _np_lock:
        _np_deadline = max(_np_deadline, time.time() + delay + NOWPLAY_HIDE_AFTER)
        if _np_thread and _np_thread.is_alive():
            return                                # already watching — just extended it
        _np_thread = Thread(target=_nowplay_watch, args=(delay,), daemon=True)
        _np_thread.start()

def cmd_now_playing():
    info = _now_playing()
    if not info:
        msg = "Nothing seems to be playing at the moment, sir."
        ui_show_transcript(msg)
        speak(msg)
        return
    msg = format_now_playing_speech(info)
    ui_show_transcript(msg)
    show_nowplay_widget(0)
    speak(msg)
    remember_exchange("What song is playing?", msg)

def cmd_play_music():
    info = _now_playing()
    if info and info.playing:
        msg = "Music is already playing, sir."
        ui_show_transcript(msg)
        speak(msg)
        return
    ui_show_transcript("Playing music.")
    if info is None and not _spotify_running():
        # Nothing open yet — launch Spotify and start it the old way
        open_application("Spotify")
        time.sleep(3)
        pyautogui.hotkey("space")
        pyautogui.hotkey("alt", "tab")
    else:
        pyautogui.press("playpause")
    show_nowplay_widget()

def cmd_pause_music():
    info = _now_playing()
    if info and not info.playing:
        ui_show_transcript("Music is already paused.")
        return
    ui_show_transcript("Pausing music.")
    pyautogui.press("playpause")
    show_nowplay_widget(0.5)

def cmd_skip_song():
    ui_show_transcript("Skipping song.")
    pyautogui.press("nexttrack")
    show_nowplay_widget()

def cmd_previous_song():
    # First press restarts the current song, second goes back a track
    ui_show_transcript("Playing previous song.")
    pyautogui.press("prevtrack")
    time.sleep(0.3)
    pyautogui.press("prevtrack")
    show_nowplay_widget()

def cmd_restart_song():
    ui_show_transcript("Restarting song.")
    pyautogui.press("prevtrack")
    show_nowplay_widget(0.5)


# ── News & Web ────────────────────────────────────────────

def cmd_news():
    ui_show_transcript("Fetching news...")
    try:
        items     = speak_while("Fetching the latest news, sir.", get_news)
        headlines = [str(item) for item in items]
        ui_update_news(headlines)
        summary = "Here are the latest headlines, sir. " + ". ".join(headlines[:3])
        ui_show_transcript("News headlines loaded.")
        speak(summary)
        remember_exchange("What is the latest news?", " | ".join(headlines[:6]))
    except Exception as e:
        presence.play_sound("error")
        msg = f"Could not retrieve news, sir: {e}"
        ui_show_transcript(msg)
        speak(msg)

def cmd_daily_text():
    webbrowser.open("https://wol.jw.org/en/wol/h/r1/lp-e")
    ui_show_transcript("Opened daily text.")
    speak("Opened the daily text, sir.")

def cmd_search_google(query: str):
    ui_show_transcript(f"Searching Google for: {query}")
    searchGoogle(query, None)

def cmd_search_youtube(query: str):
    ui_show_transcript(f"Searching YouTube for: {query}")
    searchYoutube(query, None)

def cmd_search_wikipedia(query: str):
    ui_show_transcript(f"Searching Wikipedia for: {query}")
    searchWikipedia(query, None)


# ── Timers ────────────────────────────────────────────────

def cmd_set_timer(duration: str, label: str = "Timer", replace: bool = False):
    seconds = parse_duration(duration)
    if not seconds or seconds <= 0:
        msg = f"I could not understand the duration '{duration}', sir."
        ui_show_transcript(msg)
        speak(msg)
        return
    if replace in (True, "true", "True"):
        cancel_timer(label)          # "actually make it 15" — swap the old one out
    msg = set_timer(label, seconds)
    ui_show_transcript(msg)
    speak(msg)
    ui_update_timers(get_all_timers())

def cmd_cancel_timer(label: str = "Timer"):
    msg = cancel_timer(label)
    ui_show_transcript(msg)
    speak(msg)
    ui_update_timers(get_all_timers())

def cmd_list_timers():
    msg = list_timers()
    ui_show_transcript(msg)
    speak(msg)


# ── To-Do List ────────────────────────────────────────────

# "add that to my to-do list" — "that" is something Orion just said
_REFERS_BACK = re.compile(
    r"^(?:(?:just|please|then|now)\s+)*(?:add\s+|put\s+)?(?:that|it|this|those|what you (?:just )?said)\b"
    r"|\bto-?do list\b|\bto do list\b|^add\b", re.I)


def _resolve_task(task: str) -> str:
    """If the task is really 'that', work out what 'that' was."""
    if not _REFERS_BACK.search(task.strip()) or not _router_context:
        return task
    said, replied = _router_context[-1]
    answer = quick_ask(
        f'Orion said: "{replied}"\nThe user replied: "{task}"\n'
        "The user wants to add something to their to-do list — usually something Orion "
        "just mentioned. If the user's own words already name the task, use those. "
        "Write that to-do item as a short task (under 12 words), nothing else. "
        "If it's unclear, write UNCLEAR.", model=AI_MODEL)
    answer = answer.strip().strip('"\'.').split("\n")[0]
    if not answer or "UNCLEAR" in answer.upper() or len(answer.split()) > 15:
        return task
    print(f"[Todo] '{task}' -> '{answer}'")
    return answer


def cmd_todo_add(task: str):
    task = _resolve_task(task)
    msg = add_task(task)
    ui_show_transcript(msg)
    speak(msg)
    ui_update_todo(get_tasks_for_ui())

def cmd_todo_read():
    msg = read_tasks()
    ui_show_transcript(msg)
    speak(msg)
    remember_exchange("What is on my to-do list?", msg)

def cmd_todo_complete(task: str):
    msg = complete_task(task)
    ui_show_transcript(msg)
    speak(msg)
    ui_update_todo(get_tasks_for_ui())

def cmd_todo_remove(task: str):
    msg = remove_task(task)
    ui_show_transcript(msg)
    speak(msg)
    ui_update_todo(get_tasks_for_ui())

def cmd_todo_clear_done():
    msg = clear_completed()
    ui_show_transcript(msg)
    speak(msg)
    ui_update_todo(get_tasks_for_ui())


# ── Calendar ──────────────────────────────────────────────

def _calendar_for_day(day_text: str):
    """'What have I got tomorrow / on Friday?' — just that day."""
    day = parse_day(day_text)
    if not day:
        msg = f"I'm not sure which day you mean by '{day_text}', sir."
        ui_show_transcript(msg)
        speak(msg)
        return
    try:
        events = speak_while("Checking your calendar, sir.",
                             get_upcoming_events, max_results=60)
    except CalendarError as e:
        presence.play_sound("error")
        msg = f"I could not access your calendar, sir. {e}"
        ui_show_transcript(msg)
        speak(msg)
        return
    todays = events_on(day, events)
    summary = format_day_for_speech(day, todays)
    ui_show_widget("calendar", todays)
    ui_show_transcript(summary)
    speak(summary)
    remember_exchange(f"What's on my calendar {day_phrase(day)}?", summary)

def get_calendar_events(limit: int = 8) -> list[dict]:
    """
    Upcoming events with repeating ones collapsed into a single entry.
    Fetches a wider window first so a weekly event can't fill every slot.
    """
    return group_recurring(get_upcoming_events(max_results=25))[:limit]

def cmd_calendar_read(day: str = ""):
    if day:
        return _calendar_for_day(day)
    ui_show_transcript("Fetching calendar events...")
    try:
        events  = speak_while("Checking your calendar, sir.",
                              get_calendar_events)
        summary = format_events_for_speech(events)
        ui_update_calendar(events)
        ui_show_widget("calendar", events)
        ui_show_transcript(summary)
        speak(summary)
        # Store full event details in history so follow-up questions
        # like "what time is the first one" or "add it to my tasks" work
        events_text = " | ".join(describe_event(e) for e in events) \
            if events else "No upcoming events."
        remember_exchange("What is on my calendar?", events_text)
    except CalendarError as e:
        presence.play_sound("error")
        msg = f"I could not access your calendar, sir. {e}"
        ui_show_transcript(msg)
        speak(msg)

def cmd_calendar_create(title: str, date: str, time: str = "", duration: int = 60):
    speak(f"Creating an event called {title}, sir.")
    ui_show_transcript(f"Creating: {title} on {date} {time}".strip())
    try:
        event = create_event(
            title            = title,
            date_str         = date,
            time_str         = time or None,
            duration_minutes = duration,
        )
        msg = (
            f"Done, sir. I have added {event['title']} "
            f"to your calendar on {event['start_human']}."
        )
        ui_show_transcript(msg)
        speak(msg)
        events = get_calendar_events()
        ui_update_calendar(events)
        ui_show_widget("calendar", events)
    except CalendarError as e:
        presence.play_sound("error")
        msg = f"I could not create that event, sir. {e}"
        ui_show_transcript(msg)
        speak(msg)

def cmd_calendar_reminder(title: str, date: str, time: str, remind_before: int = 10):
    # Guard — if no specific date was given, route to a timer instead
    if not date or not date.strip():
        msg = "I need a specific date for a calendar reminder, sir. If you meant a short countdown, try saying set a timer instead."
        ui_show_transcript(msg)
        speak(msg)
        return
    speak(f"Setting a reminder for {title}, sir.")
    ui_show_transcript(f"Reminder: {title} on {date} at {time}")
    try:
        event = set_reminder(
            title                   = title,
            date_str                = date,
            time_str                = time,
            reminder_minutes_before = remind_before,
        )
        msg = (
            f"Reminder set, sir. I will alert you {remind_before} minutes "
            f"before {event['title']} on {event['start_human']}."
        )
        ui_show_transcript(msg)
        speak(msg)
        events = get_calendar_events()
        ui_update_calendar(events)
        ui_show_widget("calendar", events)
    except CalendarError as e:
        presence.play_sound("error")
        msg = f"I could not set that reminder, sir. {e}"
        ui_show_transcript(msg)
        speak(msg)


def cmd_web_search(query: str):
    """
    Search the web via DuckDuckGo and stream a spoken summary.
    Used for current events, live info Orion wouldn't know from training.
    """
    ui_set_status("understanding")
    ui_show_transcript(f"Searching the web for: {query}")
    speak("Let me look that up, sir.")
    try:
        from search_control import search, format_results_for_prompt, SearchError
        results  = search(query)
        prompt   = format_results_for_prompt(query, results)
        response = stream_response(
            prompt  = prompt,
            system  = chat_system_prompt(query),
            model   = AI_MODEL,
            show_ui = True,
            max_sentences = 3,
        )
        # Replace the raw search-results prompt in history with a clean exchange
        if response.strip():
            remember_exchange(query, response)
    except Exception as e:
        presence.play_sound("error")
        msg = f"My web search came up empty, sir. {e}"
        ui_show_transcript(msg)
        speak(msg)


# ── Misc ──────────────────────────────────────────────────

def cmd_calculate(expression: str):
    """Exact arithmetic — small language models get sums wrong."""
    try:
        result = calculate(expression)
        msg = f"That's {format_number(result)}, sir."
    except Exception as e:
        print(f"[Calc] {expression!r}: {e}")
        msg = "I couldn't work that one out, sir."
    ui_show_transcript(msg)
    speak(msg)
    remember_exchange(f"What is {expression}?", msg)

def cmd_flip_coin():
    result = random.choice(["Heads", "Tails"])
    ui_show_transcript(result)
    ui_show_widget("coin", {"result": result})
    speak(f"Sir, I got {result}.")

def cmd_close_widget(widget: str):
    """Dismiss a widget by voice. widget = timer|weather|calendar|nowplay|sysdiag|coin"""
    ui_hide_widget(widget)
    msg = f"Closing the {widget} widget, sir."
    ui_show_transcript(msg)
    speak(msg)

def cmd_sleep():
    msg = "Alright sir, I will be available whenever you need me."
    ui_show_transcript(msg)
    speak(msg)
    presence.play_sound("sleep")
    ui_set_status("sleeping")
    # The conversation is kept — he remembers what you were talking about
    # when he wakes up (it's capped, so the oldest bits drop off on their own).
    awake.clear()

def cmd_wake_up():
    awake.set()
    ui_set_status("idle")
    greetMe(speak)

_routing_failed = False   # set by the dispatcher for the current request
_chat_note      = ""      # extra note for chat, for the current request only

def chat_system_prompt(message: str = "", all_memories: bool = False) -> str:
    """The personality prompt, the current date and time (so he doesn't
    say "good evening" at lunchtime) and what he remembers about you.
    The profile always goes in; notes only when `message` relates to them."""
    now  = datetime.now()
    part = ("morning" if now.hour < 12 else "afternoon" if now.hour < 17
            else "evening" if now.hour < 22 else "night")
    return (ORION_SYSTEM_PROMPT
            + f" (For reference only: it is {now.strftime('%A')} {part}, "
              f"{now.strftime('%d %B %Y')}, {now.strftime('%H:%M')}. Don't mention the date "
              f"or time unless sir asks or it genuinely matters.)"
            + memory.prompt_block(message, everything=all_memories))


# How many sentences Orion may speak in a chat reply (enforced in code)
CHAT_SENTENCES         = 2
EXPLAIN_SENTENCES      = 4
_EXPLAIN_WORDS = re.compile(
    r"\b(explain|tell me about|tell me more|describe|how does|how do|why does|why do|"
    r"what happened|walk me through|teach me|in detail|story)\b", re.I)

def chat_sentence_limit(message: str) -> int:
    return EXPLAIN_SENTENCES if _EXPLAIN_WORDS.search(message) else CHAT_SENTENCES


def cmd_chat(message: str):
    """Streams response sentence by sentence so Orion starts speaking immediately."""
    ui_set_status("understanding")
    ui_show_transcript("Thinking...")
    stream_response(
        prompt  = message,
        system  = chat_system_prompt(message) + (ROUTING_FAILED_NOTE if _routing_failed else _chat_note),
        model   = AI_MODEL,
        show_ui = True,
        max_sentences = chat_sentence_limit(message),
    )


# ── Long-term memory (see memory_control.py) ──────────────
_SAVED_LINES = ["I'll remember that, sir.", "Noted, sir.", "Consider it remembered, sir."]


def _ask_model(prompt: str) -> str:
    return quick_ask(prompt, model=AI_MODEL)


def _save_memory(said: str) -> str:
    """Save what sir said as a fact. Returns what Orion should say."""
    if re.search(r"\b(?:password|passcode|pin)\b", said, re.I):
        return "I'd rather not keep passwords, sir. Somewhere safer would be wise."
    fact, kind = memory.make_fact(said, ask_model=_ask_model)
    result = memory.add(fact, kind)
    ui_update_memory()
    if result == "known":
        return "I already know that, sir."
    if result == "empty":
        return "I'm not sure what to remember, sir."
    return random.choice(_SAVED_LINES)


def cmd_remember(fact: str = ""):
    # "Remember that" on its own means the last thing you said
    if not fact.strip() or re.fullmatch(r"(?:that|this|it)\W*", fact.strip(), re.I):
        fact = _router_context[-1][0] if _router_context else ""
    msg = _save_memory(fact) if fact.strip() else "Remember what, sir?"
    ui_show_transcript(msg)
    speak(msg)


def cmd_forget(thing: str = ""):
    gone = memory.forget(thing)
    ui_update_memory()
    msg = "Forgotten, sir." if gone else "I don't have anything like that saved, sir."
    ui_show_transcript(msg)
    speak(msg)


def cmd_recall():
    """What Orion remembers — on screen, with a short spoken summary."""
    ui_show_widget("memory", memory.all_memories())
    if memory.count() == 0:
        msg = "I haven't got anything saved about you yet, sir."
        ui_show_transcript(msg)
        speak(msg)
        return
    # Read straight from the files — no model, so nothing can be made up
    facts = [_to_you(m["text"]) for m in memory.all_memories()]
    if len(facts) == 1:
        msg = f"So far, just that {facts[0]}. Tell me anything worth keeping, sir."
    else:
        shown = facts[:4]
        msg = "Here's what I've got, sir: " + ", ".join(shown[:-1]) + f", and {shown[-1]}."
        if len(facts) > 4:
            msg += f" Plus {len(facts) - 4} more on screen."
    ui_show_transcript(msg)
    speak(msg)


def _to_you(fact: str) -> str:
    """"Sir's sister is called Mia." -> "your sister is called Mia" (for speaking)."""
    f = fact.strip().rstrip(".")
    m = re.fullmatch(r'Sir said: "(.*)"', f)
    if m:                                     # saved in his own words
        f = m.group(1)
        for a, b in [(r"\bI'm\b", "you're"), (r"\bI am\b", "you are"), (r"\bI've\b", "you've"),
                     (r"\bI\b", "you"), (r"\bmy\b", "your"), (r"\bme\b", "you"),
                     (r"\bmine\b", "yours")]:
            f = re.sub(a, b, f, flags=re.I)
        return f
    for a, b in [(r"^Sir's\b", "your"), (r"^Sir is\b", "you're"), (r"^Sir has\b", "you have"),
                 (r"^Sir\b", "you"), (r"\bSir's\b", "your"), (r"\bhis\b", "your"),
                 (r"\bhim\b", "you"), (r"\bhe\b", "you")]:
        f = re.sub(a, b, f, flags=re.I)
    # "you likes" -> "you like", "you supports" -> "you support"
    special = {"was": "were", "has": "have", "is": "are", "does": "do", "goes": "go"}
    def verb(m):
        w = m.group(1)
        if w in special:
            return "you " + special[w]
        return "you " + (w[:-1] if w.endswith("s") and not w.endswith("ss") else w)
    return re.sub(r"^you (\w+)\b", verb, f)


def ui_update_memory():
    """Refresh the Memory widget if it's open."""
    _js(f"updateMemory({json.dumps(memory.all_memories())})")


# "Shall I remember that?" — offered after you mention something personal.
_memory_offer: dict | None = None      # {"said": ..., "at": time}
_last_offer_at = 0.0
OFFER_GAP      = 120                   # seconds between offers, so he doesn't nag
_YES = ["yes", "yeah", "yep", "yup", "sure", "go on", "please do", "do it", "yes please",
        "go ahead", "remember it", "save it", "ok", "okay", "please"]
_NO  = ["no", "nah", "nope", "no thanks", "no need", "don't", "not really", "leave it"]


def _maybe_offer_memory(user_input: str, calls: list[dict]):
    global _memory_offer, _last_offer_at
    if _stop_event.is_set() or any(c["function"] != "cmd_chat" for c in calls):
        return
    if time.time() - _last_offer_at < OFFER_GAP or not memory.worth_offering(user_input):
        return
    if memory.already_known(memory.simple_fact(user_input)[0]):
        return
    _memory_offer  = {"said": user_input, "at": time.time()}
    _last_offer_at = time.time()
    speak("Shall I remember that, sir?")


def _answer_memory_offer(user_input: str) -> bool:
    """If Orion just asked "Shall I remember that?", handle yes / no. True if handled."""
    global _memory_offer
    offer, _memory_offer = _memory_offer, None
    if not offer or time.time() - offer["at"] > 60:
        return False
    if is_just(user_input, _YES):
        msg = _save_memory(offer["said"])
    elif is_just(user_input, _NO):
        msg = "Very well, sir."
    else:
        return False                   # moved on to something else
    print("[Dispatch] Answer to 'Shall I remember that?'")
    ui_show_transcript(msg)
    speak(msg)
    return True


# ──────────────────────────────────────────────────────────
# FUNCTION REGISTRY
# ──────────────────────────────────────────────────────────
FUNCTION_REGISTRY = {
    # Time
    "cmd_time":               cmd_time,
    "cmd_date":               cmd_date,
    # Weather
    "cmd_weather_spoken":     cmd_weather_spoken,
    "cmd_weather_forecast":   cmd_weather_forecast,
    # System
    "cmd_volume":             cmd_volume,
    "cmd_brightness":         cmd_brightness,
    "cmd_screenshot":         cmd_screenshot,
    "cmd_system_stats":       cmd_system_stats,
    "cmd_shutdown":           cmd_shutdown,
    "cmd_restart_system":     cmd_restart_system,
    "cmd_show_windows":       cmd_show_windows,
    # Apps
    "cmd_open_app":           cmd_open_app,
    "cmd_close_app":          cmd_close_app,
    # Music
    "cmd_play_music":         cmd_play_music,
    "cmd_pause_music":        cmd_pause_music,
    "cmd_skip_song":          cmd_skip_song,
    "cmd_previous_song":      cmd_previous_song,
    "cmd_restart_song":       cmd_restart_song,
    "cmd_now_playing":        cmd_now_playing,
    # News & Web
    "cmd_news":               cmd_news,
    "cmd_daily_text":         cmd_daily_text,
    "cmd_search_google":      cmd_search_google,
    "cmd_search_youtube":     cmd_search_youtube,
    "cmd_search_wikipedia":   cmd_search_wikipedia,
    # Timers
    "cmd_set_timer":          cmd_set_timer,
    "cmd_cancel_timer":       cmd_cancel_timer,
    "cmd_list_timers":        cmd_list_timers,
    # To-Do
    "cmd_todo_add":           cmd_todo_add,
    "cmd_todo_read":          cmd_todo_read,
    "cmd_todo_complete":      cmd_todo_complete,
    "cmd_todo_remove":        cmd_todo_remove,
    "cmd_todo_clear_done":    cmd_todo_clear_done,
    # Calendar
    "cmd_calendar_read":      cmd_calendar_read,
    "cmd_calendar_create":    cmd_calendar_create,
    "cmd_calendar_reminder":  cmd_calendar_reminder,
    # Search
    "cmd_web_search":         cmd_web_search,
    # Widgets
    "cmd_close_widget":       cmd_close_widget,
    # Misc
    "cmd_flip_coin":          cmd_flip_coin,
    "cmd_calculate":          cmd_calculate,
    "cmd_sleep":              cmd_sleep,
    "cmd_wake_up":            cmd_wake_up,
    # Memory
    "cmd_remember":           cmd_remember,
    "cmd_forget":             cmd_forget,
    "cmd_recall":             cmd_recall,
    "cmd_chat":               cmd_chat,
}


# ──────────────────────────────────────────────────────────
# TOOL DEFINITIONS  (routing prompt sent to Qwen2.5)
# ──────────────────────────────────────────────────────────
TOOL_DEFINITIONS = """
You are ORION, an AI voice assistant inspired by J.A.R.V.I.S from Iron Man.
Your job is to decide which function to call based on what the user says.

You MUST respond with ONLY JSON in this exact format and nothing else:
{"function": "<function_name>", "args": {<argument_name>: <value>}}

If a function takes no arguments use: "args": {}
Do NOT include any explanation, greeting, markdown, or extra text — only the raw JSON.

SEVERAL REQUESTS: if the user asks for more than one thing, output one JSON
object per line, in the order they asked. e.g. "pause the music and set a 5 minute timer":
{"function": "cmd_pause_music", "args": {}}
{"function": "cmd_set_timer", "args": {"duration": "5 minutes", "label": "Timer"}}
If they list several separate items for the to-do list, use one cmd_todo_add per item.

FOLLOW-UPS: recent conversation may be included for context. Use it to understand
short follow-ups like "what about tomorrow", "make it 15", "cancel that", "do that".
e.g. after a weather report, "what about tomorrow" means a forecast for the same city;
after setting a 10 minute timer, "actually make it 15" means cmd_set_timer with
duration "15 minutes" and replace true. Questions about something Orion has just said
("what time is the first one?", "say that again") are cmd_chat — the answer is in the
conversation, so don't fetch it again. After a widget was closed, "open it back up" /
"show it again" means the command that shows that widget (e.g. cmd_calendar_read for
the calendar widget), NOT cmd_open_app. Only output functions for what the user is asking NOW — never
repeat earlier requests. Replies like "yes", "no", "thanks" are cmd_chat.

Available functions:

cmd_time(city: str = "")
    Tell the current time — here, or in another city/country if one is named.
    e.g. "what time is it" -> {}, "what time is it in Tokyo" -> {"city": "Tokyo"}

cmd_date()
    Tell the user today's date.

cmd_weather_spoken(city: str = "Birmingham")
    Speak the current weather and show a weather widget.
    Default city is Birmingham.
    e.g. "what's the weather", "weather in Tokyo", "how cold is it outside"

cmd_weather_forecast(city: str = "Birmingham", days: int = 3)
    Speak a multi-day weather forecast.
    e.g. "3 day forecast", "will it rain tomorrow in Manchester"

cmd_volume(level: int = None, change: int = None)
    Set system volume. Give EITHER level (exact, 0-100) OR change (relative to now).
    Exact:    "volume to 60" -> {"level": 60}
    Relative: "a bit louder" / "turn it up" -> {"change": 10}
              "quieter" / "turn it down a bit" -> {"change": -10}
              "a lot louder" -> {"change": 25}
              "bit more" after a volume change -> same direction again
    NEVER guess a level for a relative request — use change.

cmd_brightness(level: int = None, change: int = None)
    Set screen brightness, same rules as volume.
    "brightness to 50" -> {"level": 50}, "dim the screen" -> {"change": -20},
    "brighter" -> {"change": 20}

cmd_open_app(app_name: str)
    Open an application.
    e.g. "open Spotify", "launch Chrome"

cmd_close_app(app_name: str)
    Close an application.
    e.g. "close Spotify", "kill Chrome"

cmd_screenshot()
    Take and save a screenshot.

cmd_daily_text()
    Open the daily Bible text on JW.org.

cmd_news()
    Fetch and read the latest news headlines.
    e.g. "what is happening today", "show me the news"

cmd_play_music()
    Play or resume whatever is currently queued in Spotify. NO arguments.
    ONLY use when the user says play/resume/unpause with NO specific genre or artist.
    e.g. "play music", "resume", "unpause", "continue playing"
    NEVER use for genre/artist requests like "play jazz" — use cmd_search_youtube instead.

cmd_pause_music()
    Pause music on Spotify.

cmd_skip_song()
    Skip to the next song on Spotify.

cmd_previous_song()
    Go back to the previous song on Spotify.

cmd_restart_song()
    Restart the current song from the beginning.

cmd_now_playing()
    Say what song is playing and show the Now Playing widget.
    e.g. "what's playing", "what song is this", "who sings this"

cmd_system_stats()
    Report CPU, memory, and battery status and show a diagnostics widget.
    e.g. "run diagnostics", "how is the system doing", "check cpu"

cmd_flip_coin()
    Flip a coin — heads or tails. NO arguments.
    ONLY use when explicitly asked to flip a coin. Do NOT use for rock paper scissors or dice.

cmd_shutdown()
    Shut down the computer.

cmd_restart_system()
    Restart the computer.

cmd_show_windows()
    Open Windows Task View to show all open windows.

cmd_sleep()
    Put ORION into sleep/standby mode.
    e.g. "go to sleep", "goodnight", "standby mode"

cmd_wake_up()
    Wake ORION from sleep.

cmd_search_google(query: str)
    Search Google for something.
    e.g. "search for best Python tutorials"

cmd_search_youtube(query: str)
    Search YouTube and open results in a browser.
    Use for specific music genre or artist requests e.g. "play some jazz",
    "put on lo-fi music", "play The Beatles", "find a coding playlist".
    Also for general YouTube searches e.g. "find a cooking tutorial on YouTube".

cmd_search_wikipedia(query: str)
    Look up something on Wikipedia.
    e.g. "what is the Roman Empire"

cmd_set_timer(duration: str, label: str = "Timer", replace: bool = false)
    Start a countdown timer. Speaks aloud when it finishes.
    replace — true when CHANGING a timer that was just set ("actually make it 15"),
              so the old one is cancelled instead of running two.
    duration — natural language e.g. "25 minutes", "1 hour 30 minutes"
    label    — optional name e.g. "pasta", "workout"
    USE THIS for any reminder phrased as a relative time — "in X minutes/hours".
    e.g. "remind me in 4 minutes", "alert me in half an hour",
        "set a 10 minute timer", "timer for 25 minutes called pomodoro"
    The key signal is 'in X minutes/hours' — that is a timer, NOT a calendar reminder.

cmd_cancel_timer(label: str)
    Cancel a running timer by name.
    e.g. "cancel the pasta timer"

cmd_list_timers()
    Read out all active timers and their remaining time.
    e.g. "how long is left on my timers"

cmd_todo_add(task: str)
    Add a task to the persistent to-do list.
    e.g. "add buy milk to my to-do list", "remind me to call mum"

cmd_todo_read()
    Read out all pending tasks.
    e.g. "what's on my to-do list", "what do I need to do"

cmd_todo_complete(task: str)
    Mark a task as complete.
    e.g. "mark buy milk as done", "I finished calling mum"

cmd_todo_remove(task: str)
    Remove a task from the list.
    e.g. "remove buy milk from my list"

cmd_todo_clear_done()
    Clear all completed tasks.
    e.g. "clear my completed tasks"

cmd_calendar_read(day: str = "")
    Read out Google Calendar events and show a calendar widget.
    day — only for a specific day: "today", "tomorrow", "Friday", "the 12th".
          Leave it out for everything coming up.
    e.g. "what's on my calendar" -> {}, "what have I got tomorrow" -> {"day": "tomorrow"},
         "do I have anything on Friday" -> {"day": "Friday"}

cmd_calendar_create(title: str, date: str, time: str = "", duration: int = 60)
    Create a new Google Calendar event.
    e.g. "add a meeting called Team Sync tomorrow at 2pm"

cmd_calendar_reminder(title: str, date: str, time: str, remind_before: int = 10)
    Create a calendar event with a reminder at a specific future date/time.
    ONLY use for reminders at a specific date or time of day.
    e.g. "remind me to take my medication tomorrow at 9am",
        "remind me about the dentist on Friday at 2pm"
    NEVER use for relative time like 'in 4 minutes' — use cmd_set_timer for those.
    remind_before = minutes BEFORE the event to alert, default 10.

cmd_close_widget(widget: str)
    widget must be one of: timer, weather, calendar, nowplay, sysdiag, coin
e.g. "close the weather widget", "dismiss the timer", "hide diagnostics"

cmd_calculate(expression: str)
    Arithmetic or percentages on numbers the user says. Write it as a Python
    expression — never work out the answer yourself. Unit conversions and
    facts ("how many ml in a pint") are cmd_chat, not this.
    e.g. "what's 17% of 240" -> {"expression": "17/100*240"},
         "what is 25 times 4" -> {"expression": "25*4"},
         "square root of 81" -> {"expression": "81**0.5"}

cmd_remember(fact: str)
    Save something about the user to long-term memory. fact = what to remember,
    in the user's words ("" for "remember that" on its own).
    e.g. "remember that my sister is called Mia", "remember I take my coffee black"
    NOT for tasks or reminders: "remember to buy milk" / "remind me to…" is cmd_todo_add.

cmd_forget(thing: str)
    Delete something from long-term memory. thing = what to forget, or "" for
    "forget that" (the last thing remembered).
    e.g. "forget that", "forget my sister's name"

cmd_recall()
    Say and show what Orion remembers about the user.
    e.g. "what do you know about me", "what do you remember about me"

cmd_chat(message: str)
Use for general questions, conversation, jokes, or anything that does not
match any function above.
message must be the user's exact words, copied verbatim.
NEVER answer the question yourself — another step does that.
e.g. "tell me a joke", "what is the speed of light"
"""


# ──────────────────────────────────────────────────────────
# OLLAMA — FUNCTION ROUTING
# ──────────────────────────────────────────────────────────
MAX_CALLS_PER_REQUEST = 3   # safety cap on "do X and Y and Z"

# Commands that undo, remove or close something (or add a to-do) only run if your own words
# ask for it — small models sometimes "helpfully" add them on their own
# (e.g. cancelling the pasta timer when you set a new one).
_ASKED_FOR = {
    "cmd_cancel_timer":    r"cancel|stop|remove|delete|kill|get rid|never ?mind|forget|scrap|actually|instead|change|make it",
    "cmd_todo_add":        r"\badd|\bput\b|to-?do|to do|\blist\b|remind|note|write .* down|jot",
    "cmd_todo_remove":     r"remove|delete|take .* off|cross .* off|get rid|scrap",
    "cmd_todo_clear_done": r"clear|remove|delete|tidy",
    "cmd_close_app":       r"close|quit|kill|exit|shut",
    "cmd_shutdown":        r"shut ?down|turn off|power off|switch off",
    "cmd_restart_system":  r"restart|reboot",
    "cmd_forget":          r"forget|delete|remove|erase|wipe|don't remember",
    "cmd_remember":        r"remember|memori|note|save|keep in mind|don't forget|make a note",
    "cmd_sleep":           r"sleep|night|bed|standby|break|done|that's all|dismiss|rest",
}
# Swapping out a timer ("replace") needs a change-of-mind word too
_REPLACE_WORDS = r"actually|instead|change|make it|no,|switch|rather"


_NUMBER_SAID = re.compile(
    r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"twenty|thirty|forty|fifty|hundred|thousand|million|half|quarter|dozen)\b")
_HAS_OPERATOR = re.compile(r"[-+*/%^]")


def _calc_is_genuine(args: dict, said: str) -> bool:
    """
    The calculator only runs a real sum on numbers you said. Otherwise the
    model has usually written its own (possibly wrong) answer as the
    "expression" — e.g. "how many ml in a pint" -> "200.0".
    """
    expr = str(args.get("expression", ""))
    return bool(_NUMBER_SAID.search(said)) and bool(_HAS_OPERATOR.search(expr.lstrip("-")))


def _vet_calls(calls: list[dict], user_input: str) -> list[dict]:
    """Drop unasked-for destructive commands, duplicates and extra chats."""
    said, kept, seen, chatted = user_input.lower(), [], set(), False
    for c in calls:
        fn, args = c["function"], dict(c.get("args") or {})
        if fn == "cmd_calculate" and not _calc_is_genuine(args, said):
            print(f"[Dispatch] Not a real sum ({args.get('expression')!r}) — answering in chat")
            fn, args = "cmd_chat", {"message": user_input}
        pattern = _ASKED_FOR.get(fn)
        if pattern and not re.search(pattern, said):
            print(f"[Dispatch] Skipping {fn} — you didn't ask for that")
            continue
        if fn == "cmd_set_timer" and str(args.get("replace")).lower() == "true" \
                and not re.search(_REPLACE_WORDS, said):
            print("[Dispatch] Not replacing a timer — you didn't ask to change one")
            args["replace"] = False
        if fn == "cmd_chat":
            if chatted:
                continue                      # one chat reply per request
            chatted = True
        key = (fn, json.dumps(args, sort_keys=True))
        if key in seen:
            continue                          # exact duplicate
        seen.add(key)
        kept.append({"function": fn, "args": args})
    return kept

# The last couple of exchanges (what you said + what Orion said back),
# given to the router so follow-ups make sense. Kept through sleep.
_router_context = deque(maxlen=2)
_reply_log      = None            # collects Orion's lines during a request


def _router_context_text() -> str:
    return "\n".join(f'User: "{u}"\nOrion: "{o}"' for u, o in _router_context)


def _parse_calls(raw: str) -> list[dict]:
    """
    Read one or more JSON function calls from the model's reply.
    Accepts one object, several objects (one per line), or a JSON list.
    Unknown functions are dropped.
    """
    # Some models leak their "thinking" even with it switched off, e.g.
    #   {"function": "cmd_chat", …}  </think>  {"function": "cmd_time", …}  Wait, no…
    # Drop whole <think>…</think> blocks; at a stray tag, keep only the side
    # that has JSON (the part before it, if any) so rambling can't add commands.
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    if "</think>" in raw or "<think>" in raw:
        before, _, after = re.split(r"(</?think>)", raw, maxsplit=1)
        raw = before if "{" in before else after
    raw = "\n".join(l for l in raw.splitlines() if not l.strip().startswith("```"))
    decoder, i, found = json.JSONDecoder(), 0, []
    while i < len(raw):
        if raw[i] in " \t\r\n,":
            i += 1
            continue
        try:
            obj, i = decoder.raw_decode(raw, i)
        except json.JSONDecodeError:
            break                                  # trailing junk — keep what we have
        found.extend(obj if isinstance(obj, list) else [obj])

    calls = []
    for c in found:
        if not isinstance(c, dict) or c.get("function") not in FUNCTION_REGISTRY:
            print(f"[AI] Ignoring invalid call: {c!r}")
            continue
        args = c.get("args") if isinstance(c.get("args"), dict) else {}
        calls.append({"function": c["function"], "args": args})
    return calls[:MAX_CALLS_PER_REQUEST]


def _ollama_function_calls(user_input: str) -> list[dict]:
    """
    Ask Qwen which function(s) to call. Returns a list of calls.
    An empty list means it couldn't work it out.
    """
    raw = stream_function_call(user_input, TOOL_DEFINITIONS, model=AI_MODEL,
                               context=_router_context_text())
    calls = _parse_calls(raw) if raw else []
    if not calls:
        print(f"[AI] Couldn't read a command from: {raw[:200]!r}")
    return calls


def _words_from_user(message: str, user_input: str) -> bool:
    """True if a chat message is mostly the user's own words (not Qwen's answer)."""
    said  = set(re.findall(r"[a-z']+", user_input.lower()))
    words = re.findall(r"[a-z']+", str(message).lower())
    return bool(words) and sum(w in said for w in words) / len(words) >= 0.6


def warm_up_model():
    """
    Run one throwaway routing request at startup. This loads Qwen into
    VRAM (it then stays loaded — see KEEP_ALIVE in streaming_control)
    so your first real command doesn't wait for the model to load.
    """
    start = time.time()
    try:
        stream_function_call("what time is it", TOOL_DEFINITIONS, model=AI_MODEL)
        print(f"[AI] Model warmed up in {time.time() - start:.1f}s")
    except Exception as e:
        print(f"[AI] Warm-up failed (Orion will still work): {e}")


# ──────────────────────────────────────────────────────────
# DISPATCHER
# ──────────────────────────────────────────────────────────
def dispatch(user_input: str):
    """Route a spoken command through AI function-calling and execute it."""
    print(f"[Dispatch] Input: {user_input!r}")
    ui_set_status("understanding")

    # If routing + the command take a moment, Orion says "One moment, sir."
    # Quick commands speak before the delay, which cancels it automatically.
    presence.schedule_ack()
    try:
        _run_dispatch(user_input)
    finally:
        presence.cancel_ack()   # silent commands (pause, volume) never get an ack


def _run_dispatch(user_input: str):
    global _routing_failed, _reply_log, _chat_note
    _routing_failed = False
    _chat_note      = ""
    _reply_log      = []
    _stop_event.clear()

    # "Shall I remember that, sir?" — "yes" / "no"
    if _answer_memory_offer(user_input):
        _router_context.append((user_input, " ".join(_reply_log)[:300]))
        _reply_log = None
        return

    # Simple, unambiguous phrases skip Qwen entirely (see fast_path.py)
    call = match_fast_path(user_input)
    if call:
        print("[Dispatch] Fast path")
        calls = [call]
    else:
        calls = _vet_calls(_ollama_function_calls(user_input), user_input)
        if not calls:
            _routing_failed = True
            calls = [{"function": "cmd_chat", "args": {"message": user_input}}]

    try:
        for call in calls:
            fn_name = call["function"]
            args    = call.get("args", {})

            # The router sometimes writes its OWN answer into the chat message
            # instead of passing on what you said. Use your exact words unless
            # it's one part of a multi-step request ("…and tell me a joke").
            if fn_name == "cmd_chat":
                msg = args.get("message", "")
                if len(calls) == 1 or not _words_from_user(msg, user_input):
                    msg = user_input
                if len(calls) > 1:
                    _chat_note = OTHER_PARTS_DONE_NOTE
                args = {"message": msg}

            if _stop_event.is_set():
                print("[Dispatch] Stopped — skipping the rest")
                break
            print(f"[Dispatch] -> {fn_name}({args})")
            _run_one(fn_name, args, user_input)
        _maybe_offer_memory(user_input, calls)
    finally:
        _stop_event.clear()
        reply = " ".join(_reply_log or [])
        _router_context.append((user_input, reply[:300] or "(done, nothing said)"))
        _reply_log = None


_OFFLINE_ERRORS = re.compile(
    r"unable to find the server|getaddrinfo|name resolution|connection|timed out|"
    r"network is unreachable|no route to host|max retries", re.I)


def _looks_offline(e: Exception) -> bool:
    return bool(_OFFLINE_ERRORS.search(f"{type(e).__name__} {e}"))


def _run_one(fn_name: str, args: dict, user_input: str):
    global _routing_failed
    fn = FUNCTION_REGISTRY.get(fn_name, cmd_chat)
    # Drop options the command doesn't have (models sometimes invent them,
    # e.g. cmd_list_timers(label="pasta")) instead of failing outright.
    params = inspect.signature(fn).parameters
    if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
        extra = [k for k in args if k not in params]
        if extra:
            print(f"[Dispatch] Ignoring unknown option(s) for {fn_name}: {extra}")
            args = {k: v for k, v in args.items() if k in params}
    try:
        fn(**args) if args else fn()
    except TypeError as e:
        print(f"[Dispatch] Argument error for {fn_name}: {e}")
        _routing_failed = True
        cmd_chat(user_input)
    except Exception as e:
        print(f"[Dispatch] Unexpected error in {fn_name}: {e}")
        presence.play_sound("error")
        if _looks_offline(e):
            msg = "I can't reach that without the internet, sir."
        else:
            msg = "I ran into an issue with that, sir. Please try again."
        ui_show_transcript(msg)
        speak(msg)


# ──────────────────────────────────────────────────────────
# MAIN ASSISTANT LOOP
# ──────────────────────────────────────────────────────────
def assistant_logic():
    # Load Qwen into VRAM in the background so the first command is fast
    Thread(target=warm_up_model, daemon=True).start()

    # Give pywebview time to finish loading the HTML/JS
    time.sleep(2.5)

    # Initialise modules that need callbacks
    pygame.mixer.init()
    presence.init(_tts_loop)
    memory.init()
    voice.init(_tts_loop, clean_fn=_spoken_text, on_mode_change=_on_voice_mode)
    Thread(target=presence.prepare_backup_acks, daemon=True).start()
    ear.init(on_mode_change=_on_ear_mode)
    ui_set_version()
    init_streaming(speak, ui_show_transcript, should_stop=_stop_event.is_set,
                   prefetch_fn=voice.prefetch)
    init_timers(speak, ui_show_transcript, ui_update_timers,
                alert_fn=lambda: presence.play_sound("timer", wait=True))

    presence.play_sound("startup")
    speak("Activating Orion Mark 2.")
    ui_show_transcript("Orion MK2 online and ready, sir.")
    greetMe(speak)
    ui_set_status("idle")

    # Push persisted todo data now the window is ready
    ui_update_todo(get_tasks_for_ui())

    while True:
        try:
            # ── SLEEP MODE ──────────────────────────────
            if not awake.is_set():
                if listen_for_wake():
                    presence.play_chime()
                    cmd_wake_up()
                continue

            # ── ACTIVE MODE ─────────────────────────────
            query = take_command().lower()

            if query == "none" or not query.strip():
                ui_set_status("idle")
                continue

            # Handle sleep/wake instantly without going to the AI.
            # Only when that's (almost) all you said — "hey Orion, what's
            # the time" should answer the time, not just greet you.
            if is_just(query, SLEEP_PHRASES):
                cmd_sleep()
                continue
            if is_just(query, WAKE_PHRASES, fuzzy=True):
                presence.play_chime()
                cmd_wake_up()
                continue

            presence.play_sound("got_it")
            dispatch(query)
            # dispatch may have sent Orion to sleep — don't overwrite that
            ui_set_status("idle" if awake.is_set() else "sleeping")

        except Exception as e:
            print(f"[Loop] Unhandled error: {e}")
            ui_set_status("error")
            time.sleep(1)
            ui_set_status("idle")


# ──────────────────────────────────────────────────────────
# STOP CONTROLS
# ──────────────────────────────────────────────────────────
class OrionApi:
    """Functions the UI can call (window.pywebview.api.<name>)."""
    def stop(self):
        stop_speaking()
        return True

    def show_memory(self):
        ui_show_widget("memory", memory.all_memories())
        return True

    def forget_memory(self, text):
        ok = memory.remove_exact(text)
        ui_update_memory()
        return ok


def _start_stop_key():
    """Watch for STOP_KEY anywhere in Windows, even when Orion is in the background."""
    try:
        import keyboard
    except ImportError:
        print("[Stop key] Run 'pip install keyboard' to enable the stop key.")
        return

    def on_press(event):
        if event.name == STOP_KEY:
            stop_speaking()

    try:
        keyboard.on_press(on_press)          # doesn't block the key
        print(f"[Stop key] Press {STOP_KEY!r} to cut Orion off.")
    except Exception as e:
        print(f"[Stop key] Couldn't start: {e}")


# ──────────────────────────────────────────────────────────
# ENTRY POINT
# ──────────────────────────────────────────────────────────
def main():
    global window

    html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orion_ui.html")
    if not os.path.exists(html_path):
        raise FileNotFoundError(
            f"orion_ui.html not found at {html_path}\n"
            "Make sure orion_ui.html is in the same directory as main.py."
        )

    window = webview.create_window(
        title            = "ORION MK2",
        url              = html_path,
        fullscreen       = True,
        background_color = "#050a0f",
        min_size         = (1024, 600),
        js_api           = OrionApi(),      # lets the UI call stop() when you click
    )

    _start_stop_key()

    Thread(target=assistant_logic, daemon=True).start()
    Thread(target=_stats_loop,     daemon=True).start()

    webview.start(debug=False)


if __name__ == "__main__":
    main()