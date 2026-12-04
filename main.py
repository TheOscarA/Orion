"""
ORION MK2 — main.py
────────────────────────────────────────────────────────────
Only Real Intelligence Orchestrates Nonsense
Inspired by J.A.R.V.I.S. from Iron Man · Created by TheOscarA

Starts Orion: the window, the microphone loop, sleep/wake and the stop key.

Where things live now:
    orion.py         the model, personality prompt, version, speaking, UI bridge
    brain.py         working out what you asked for and running it
    skill_system.py  loading the skills folder
    skills/          everything Orion can do — one file per group
                     ("reload skills" picks up changes without a restart)

Ollama model:
    ollama pull qwen3:4b-instruct-2507-q4_K_M
────────────────────────────────────────────────────────────
"""

import faulthandler

# Everything printed also goes to logs/ (so nothing's lost when a window closes),
# and if Orion ever crashes inside a library, where it happened is written there too.
import helpers.log_file as log_file
_LOG = log_file.start()
faulthandler.enable(file=_LOG)

# Load the backup voice's engine (onnxruntime) first, on the main thread,
# before anything else starts. Loading it in a background thread at the same
# moment as other native libraries crashed Windows ("access violation").
try:
    import onnxruntime  # noqa: F401
except Exception as e:
    print(f"[TTS] onnxruntime didn't load ({type(e).__name__}: {e}) — backup voice off")

import json
import os
import sys
import time
from pathlib import Path
from threading import Thread

import psutil
import pygame
import speech_recognition as sr
import webview

import orion
import brain
import helpers.phone_link as phone_link
import helpers.presence as presence
import skill_system
import helpers.voice_control as voice
import helpers.hearing_control as ear
import helpers.memory_control as memory
from orion import (awake, speak, stop_speaking, ui_set_status, ui_show_transcript,
                   ui_add_conv, ui_update_sys_stats, ui_update_timers, ui_update_todo,
                   ui_set_ear_mode, ui_set_voice_mode, ui_set_version, show_widget,
                   ui_update_memory, stop_event, tts_loop, spoken_text)
from helpers.fast_path import phrase_in, is_just
from helpers.GreetMe import greetMe
from helpers.streaming_control import init as init_streaming
from helpers.timer_control import init as init_timers
from helpers.todo_control import get_tasks_for_ui, add_task, remove_task, complete_task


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
# Ending on one of these is almost never a finished sentence ("set a timer and"),
# so if the rest doesn't come Orion asks instead of guessing. Ending on the others
# can be fine ("what's it like", "go on then"), so he just carries on with those.
NEVER_LAST_WORDS = {"and", "or", "but", "the", "a", "an", "my", "your", "called",
                    "because", "if", "than", "into", "plus", "also"}

# Press this while Orion is talking to cut him off (you can also click
# the orb or the status strip). It doesn't block the key, so typing it
# still works — it only does anything while Orion is speaking or thinking.
STOP_KEY = "|"


# ──────────────────────────────────────────────────────────
# VOICE / EAR MODE (online ↔ offline)
# ──────────────────────────────────────────────────────────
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
    # The screen stays on LISTENING while the words are recognised — it only
    # changes once Orion has decided you've finished (brain.dispatch does that).
    # Flicking to "thinking" here made it look like he'd stopped listening
    # when he was actually about to wait for the rest of the sentence.
    # Google, or the offline ear (Parakeet) if the connection is down
    return ear.recognize(r, audio)


def take_command() -> str:
    try:
        print("[Orion] Listening...")
        _mic_status("listening")
        started = time.time()
        query = _hear(timeout=5)
        if not query:
            _mic_status("idle")
            return "none"
        if orion.spoke_since(started):        # he talked (timer, new skill…) — that was him
            print(f"[Orion] Ignored (I was talking): {query}")
            _mic_status("idle")
            return "none"

        # Stopped on "and", "to", "my"…? Wait briefly for the rest.
        for _ in range(2):
            words = query.lower().split()
            if not words or words[-1] not in HANGING_WORDS:
                break
            print(f"[Orion] Heard so far: {query} — waiting for the rest...")
            ui_show_transcript(f"{query} …")          # on screen only, so you can keep talking
            _mic_status("listening")
            rest = _hear(timeout=CONTINUE_WAIT)
            if not rest:
                break
            query = f"{query} {rest}"

        words = query.lower().split()
        if words and words[-1] in NEVER_LAST_WORDS and not orion.spoke_since(started):
            print(f"[Orion] Only got half of it: {query}")
            ui_add_conv("you", f"{query} …")
            speak(f"I only caught “{query}”. Say that again, sir?")
            _mic_status("idle")
            return "none"

        if orion.spoke_since(started):
            print(f"[Orion] Ignored (I was talking): {query}")
            _mic_status("idle")
            return "none"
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


def _todo_in_background(action, text, exact=False):
    """Run a to-do change from the panel without freezing the window, then
    redraw the panel from Google Tasks so it always shows the real list."""
    def run():
        try:
            msg = action(str(text), exact=exact) if exact else action(str(text))
            print(f"[Todo] {msg}")
        except Exception as e:
            print(f"[Todo] Panel action failed: {type(e).__name__}: {e}")
            orion.ui_show_transcript("I couldn't update your to-do list, sir.")
        ui_update_todo(get_tasks_for_ui())
    Thread(target=run, daemon=True).start()


UI_SETTINGS_FILE = Path(__file__).resolve().parent / "ui_settings.json"


def _load_ui_settings() -> dict:
    try:
        return json.loads(UI_SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _mic_status(status: str):
    """Status changes from the microphone loop — skipped while a typed
    message is being handled, so the screen doesn't flick to LISTENING."""
    if not brain.busy():
        ui_set_status(status)


def _handle_typed(text: str):
    try:
        if not awake.is_set():             # typing wakes him, quietly
            awake.set()
        brain.dispatch(text, typed=True)
    except Exception as e:
        print(f"[Chat] Error: {e}")
    finally:
        orion.ui_chat_done()
        ui_set_status("idle" if awake.is_set() else "sleeping")


def _handle_phone(text: str) -> str:
    """A message from your phone (Telegram). Handled like typed chat — quietly,
    without waking Orion — and the reply goes back to the phone."""
    orion.ui_js(f"addConvEntry('you', {json.dumps('📱 ' + text)}, true)")
    try:
        return brain.dispatch(text, typed=True, source="phone")
    finally:
        orion.ui_chat_done()
        ui_set_status("idle" if awake.is_set() else "sleeping")


def _timer_speak(text: str):
    """Timer announcements: said out loud, and sent to your phone if Orion's asleep
    (the closest he gets to knowing you've left the room)."""
    if not awake.is_set():
        phone_link.send(f"⏰ {text}")
    speak(text)


def _run_skill(name: str):
    s = skill_system.get(name)
    if s:
        s.fn()


def _wake_up():
    if skill_system.get("cmd_wake_up"):
        _run_skill("cmd_wake_up")
    else:                                  # skills folder broken — still wake up
        awake.set()
        ui_set_status("idle")
        greetMe(speak)


# ──────────────────────────────────────────────────────────
# MAIN ASSISTANT LOOP
# ──────────────────────────────────────────────────────────
# If Orion ever freezes during start-up, this prints where every thread is
# stuck (it works even when Python itself is frozen), so the cause is obvious.
STARTUP_WATCHDOG = 60     # seconds

# Summarise unread emails as part of the startup greeting
CHECK_EMAIL_ON_STARTUP = True


def assistant_logic():
    faulthandler.dump_traceback_later(STARTUP_WATCHDOG, exit=False, file=_LOG)
    skill_system.load_skills()        # everything in the skills/ folder
    # Load the model into VRAM in the background so the first command is fast
    Thread(target=brain.warm_up, daemon=True).start()

    # Give pywebview time to finish loading the HTML/JS
    time.sleep(2.5)

    # Initialise modules that need callbacks
    pygame.mixer.init()
    presence.init(tts_loop)
    memory.init()
    voice.init(tts_loop, clean_fn=spoken_text, on_mode_change=_on_voice_mode)
    Thread(target=presence.prepare_backup_acks, daemon=True).start()
    ear.init(on_mode_change=_on_ear_mode)
    ui_set_version()
    orion.ui_js(f"applyUiSettings({json.dumps(_load_ui_settings())})")
    # Typed requests aren't spoken, so don't make audio for them in advance
    init_streaming(speak, orion.ui_stream_text, should_stop=stop_event.is_set,
                   prefetch_fn=lambda s: None if orion.request.quiet else voice.prefetch(s))
    init_timers(_timer_speak, ui_show_transcript, ui_update_timers,
                alert_fn=lambda: presence.play_sound("timer", wait=True))

    phone_link.start(_handle_phone)          # Telegram (if telegram.json is set up)

    presence.play_sound("startup")
    speak("Activating Orion Mark 2.")
    ui_show_transcript("Orion MK2 online and ready, sir.")
    faulthandler.cancel_dump_traceback_later()      # started fine
    greetMe(speak, check_email=CHECK_EMAIL_ON_STARTUP)
    ui_set_status("idle")

    # Push persisted todo data now the window is ready
    ui_update_todo(get_tasks_for_ui())

    while True:
        try:
            # ── SLEEP MODE ──────────────────────────────
            if not awake.is_set():
                if listen_for_wake():
                    presence.play_chime()
                    _wake_up()
                continue

            # ── ACTIVE MODE ─────────────────────────────
            query = take_command().lower()

            if query == "none" or not query.strip():
                _mic_status("idle")
                continue

            # Handle sleep/wake instantly without going to the AI.
            # Only when that's (almost) all you said — "hey Orion, what's
            # the time" should answer the time, not just greet you.
            if is_just(query, SLEEP_PHRASES):
                _run_skill("cmd_sleep")
                continue
            if is_just(query, WAKE_PHRASES, fuzzy=True):
                presence.play_chime()
                _wake_up()
                continue

            presence.play_sound("got_it")
            brain.dispatch(query)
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

    def widget_closed(self, widget_type):
        orion.widget_closed(str(widget_type))
        return True

    # ── To-do panel buttons (Google Tasks) ──
    def add_task_ui(self, text):
        _todo_in_background(add_task, text)
        return True

    def remove_task_ui(self, text):
        _todo_in_background(remove_task, text, exact=True)
        return True

    def complete_task_ui(self, text):
        _todo_in_background(complete_task, text, exact=True)
        return True

    def open_link(self, url):
        """A link clicked in the chat — open it in your normal browser."""
        import webbrowser
        if str(url).startswith(("http://", "https://")):
            webbrowser.open(str(url))
        return True

    def save_ui_setting(self, key, value):
        """Chat/workspace and where you've dragged widgets — kept between runs."""
        settings = _load_ui_settings()
        settings[str(key)] = value
        try:
            UI_SETTINGS_FILE.write_text(json.dumps(settings, indent=1), encoding="utf-8")
        except OSError as e:
            print(f"[UI] Couldn't save settings: {e}")
        return True

    def send_text(self, text):
        """Something typed in chat mode. Handled like speech, but answered in text."""
        text = str(text or "").strip()
        if text:
            Thread(target=_handle_typed, args=(text,), daemon=True).start()
        return True

    def forget_memory(self, text):
        ok = memory.remove_exact(text)
        ui_update_memory()
        return ok

    def show_memory(self):
        show_widget("memory", memory.all_memories())
        return True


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

    orion.set_window(window)
    _start_stop_key()

    Thread(target=assistant_logic, daemon=True).start()
    Thread(target=_stats_loop,     daemon=True).start()

    webview.start(debug=False)


if __name__ == "__main__":
    main()