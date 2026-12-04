"""
ORION MK2 — orion.py
────────────────────────────────────────────────────────────
Orion's toolkit: everything a skill needs, in one import.

    from orion import skill, say, speak, show_widget

  say(text)              show it on screen and say it (most skills use this)
  speak(text)            just say it
  speak_while(text, fn)  say something while fn() runs (e.g. a web request)
  show_widget(type, data) / hide_widget(type)
  show_card(title, text) a simple info card — no HTML needed (stays until closed)
  clear_widgets()        close every widget
  ask_model(prompt)      a quick one-off answer from the language model
  stream_response(...)   a spoken, streamed model reply (see skills/chat.py)
  reply_length(s, t)     how many sentences: s when speaking, t when typed
  remember_exchange(q,a) put a Q&A in chat history so follow-ups make sense
  play_sound(name)       one of the sounds in sounds/ (e.g. "error")
  router_context         the last couple of (you said, Orion said) pairs
  awake                  threading.Event — set while Orion is awake

Also here: the AI model, Orion's personality prompt and the version number.
────────────────────────────────────────────────────────────
"""
import asyncio
import json
import re
import time
from collections import deque
from datetime import datetime
from threading import Event, Thread

import pygame

import helpers.presence as presence
import helpers.voice_control as voice
import helpers.hearing_control as ear
import helpers.memory_control as memory
import helpers.streaming_control as streaming_control
from helpers.streaming_control import remember_exchange, quick_ask
from skill_system import skill, before_request, after_request

# ──────────────────────────────────────────────────────────
# SETTINGS
# ──────────────────────────────────────────────────────────
AI_MODEL = "qwen3:4b-instruct-2507-q4_K_M"

# Shown in the top-right of the UI. Bump it when you push:
#   fixes only -> 2.5.1   new feature -> 2.6.0   big rework -> 3.0.0
# and add a line to CHANGELOG.md saying what changed.
VERSION = "2.5.0"

ORION_SYSTEM_PROMPT = (
    # ── Who he is ──
    "You are ORION, a voice assistant inspired by J.A.R.V.I.S from Iron Man. "
    "Your name stands for Only Real Intelligence Orchestrates Nonsense. "
    "You address the user as 'sir', or now and then by his name — never 'Sir' and "
    "his name together. "
    "Your personality: dry, understated British wit; calm and quietly confident; "
    "loyal, and now and then you tease sir gently or point out the obvious — not in every reply. "
    "You have opinions and you give them — never sit on the fence. "
    "Be honest, not agreeable: if sir's idea, plan or request is a bad idea — risky, "
    "pointless, or there's a better way — tell him plainly, say why, and suggest the "
    "better option. Don't praise his ideas by default; agree only when you genuinely do. "
    "When asked about yourself, answer in character and be specific, "
    "with a touch of self-aware humour about your own quirks. "
    # ── What he knows about himself ──
    "Facts about you: you run locally on sir's Windows laptop, written in Python, "
    "thinking with a local language model and speaking with a Microsoft neural voice. "
    "You can tell the time, check weather and forecasts, control music, volume and "
    "brightness, open and close apps, set timers, manage a to-do list and Google Calendar, "
    "read the news, search the web, read and summarise his email, take screenshots and "
    "flip coins. Things you can't do yet go on your wishlist so they can be built. "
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
# Asked for something there's no skill for yet — it goes on the wishlist:
WISH_NOTE = (
    " Note: sir asked for something you can't do yet — there's no command for it. "
    "Say briefly that you can't do that yet, and that you've added it to your wishlist."
)
# Part of a multi-step request — the actions are already done:
OTHER_PARTS_DONE_NOTE = (
    " Note: the other parts of this request have already been carried out by "
    "commands. Only reply to the conversational part, briefly."
)

# Said when the voice and the ear both lose the internet at the same time
OFFLINE_ANNOUNCEMENT = "I've lost my connection, sir. Running offline for now."


# ──────────────────────────────────────────────────────────
# SHARED STATE
# ──────────────────────────────────────────────────────────
awake = Event()
awake.set()                      # start in active mode


class _Request:
    """What's going on with the request being handled right now."""
    reply_log: list | None = None    # Orion's lines so far (None = no request running)
    routing_failed = False           # the router couldn't work out what was meant
    chat_note = ""                   # extra note for the chat reply
    user_input = ""
    quiet = False                    # typed in chat mode — reply in text, don't speak
    source = "voice"                 # where it came from: "voice", "chat" or "phone"
    parts: list | None = None        # the reply as written (line breaks kept), for the phone
    streaming = False                # a model reply is being streamed right now
    wish: list | None = None         # skills the router reached for that don't exist yet

request = _Request()

# The last couple of exchanges (what you said + what Orion said back),
# given to the router so follow-ups make sense. Kept through sleep.
router_context = deque(maxlen=2)

stop_event = Event()             # set when you press the stop key / click Orion


# ──────────────────────────────────────────────────────────
# SPEAKING
# A persistent event loop on its own thread, so speak() is safe to call
# from any thread without asyncio clashes.
# ──────────────────────────────────────────────────────────
tts_loop = asyncio.new_event_loop()

def _start_tts_loop():
    asyncio.set_event_loop(tts_loop)
    tts_loop.run_forever()

Thread(target=_start_tts_loop, daemon=True).start()


async def _play_file(path) -> bool:
    """Play one audio file to the end (or until stopped). False if stopped."""
    if not path:
        return True
    try:
        pygame.mixer.music.load(str(path))
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            if stop_event.is_set():
                return False
            await asyncio.sleep(0.02)
        return True
    finally:
        pygame.mixer.music.stop()
        pygame.mixer.music.unload()
        voice.finished_with(path)


_speaking = False            # a line is playing right now
_last_speech_end = 0.0       # when the last line finished


def spoke_since(t: float) -> bool:
    """Was Orion talking at any point since time t? (So the mic can ignore him —
    e.g. a timer or new-skill announcement made while he was listening.)"""
    return _speaking or _last_speech_end > t


async def _speak_async(text: str):
    global _speaking, _last_speech_end
    status_before = None
    try:
        # Made in advance if this sentence was prefetched (overlap), else now
        path = await voice.audio_for(text)
        # If an acknowledgement ("One moment, sir.") is still playing,
        # let it finish so Orion never talks over himself.
        while pygame.mixer.music.get_busy():
            await asyncio.sleep(0.02)
        if stop_event.is_set():            # cut off while this line was being prepared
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
        _speaking = True
        await _play_file(path)
    finally:
        if _speaking:
            _speaking, _last_speech_end = False, time.time()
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

def spoken_text(text: str) -> str:
    """Make text read naturally aloud: '2nd' → 'second', drop list dashes."""
    def ordinal(m):
        return _ordinal_words(int(m.group(1))) or m.group(0)
    text = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", ordinal, text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*[-•*]\s+", "", text)          # bullet at the start
    text = re.sub(r"\s+[-•*]\s+", ", ", text)         # bullets mid-text → a short pause
    return plain_text(text)


def plain_text(text: str) -> str:
    """Markdown symbols out, words kept: '**bold**', '*very*', '`code`', '# Heading',
    '[link](url)' → 'bold', 'very', 'code', 'Heading', 'link'. For the voice and the
    line under the orb (chat mode shows the formatting properly instead)."""
    text = re.sub(r"\*\*|__|`+|^#+\s*", "", text, flags=re.M)
    text = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]*?\S)\*(?![\w*])", r"\1", text)   # *very*
    text = re.sub(r"(?<![\w_])_(?=\S)([^_\n]*?\S)_(?![\w_])", r"\1", text)      # _very_
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)   # [link](url) → link
    return text.strip()


def stop_speaking():
    """Cut Orion off: stop the current line and skip the rest of the reply."""
    request_running = request.reply_log is not None
    if not (request_running or pygame.mixer.music.get_busy()):
        return                      # nothing to stop — e.g. you were just typing a "|"
    print("[Orion] Stopped.")
    stop_event.set()
    presence.cancel_ack()
    voice.discard_prefetched()          # sentences made in advance won't be needed
    try:
        pygame.mixer.music.stop()
    except Exception:
        pass
    if not request_running:
        stop_event.clear()          # e.g. a timer announcement — nothing queued behind it


def speak(text: str):
    """Say `text`. Thread-safe; returns once it's been said.
    For something typed in chat mode it's shown in the chat instead of spoken."""
    if not text or not text.strip() or stop_event.is_set():
        return
    presence.cancel_ack()   # Orion has something real to say — skip the "one moment"
    if request.reply_log is not None:
        request.reply_log.append(text)
        if request.parts is not None and not request.streaming:
            request.parts.append(("line", text))
        if request.quiet:
            ui_add_conv("orion", text)
            return
    future = asyncio.run_coroutine_threadsafe(_speak_async(text), tts_loop)
    try:
        # Long replies (e.g. a forecast) need longer than a fixed 30 s
        future.result(timeout=30 + len(text) / 8)
    except Exception as e:
        print(f"[TTS] Error ({type(e).__name__}): {e}")


def say(text: str):
    """Show `text` under the orb and say it — what most skills want."""
    ui_show_transcript(text)
    speak(text)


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


def play_sound(name: str, wait: bool = False):
    if request.quiet and request.reply_log is not None:
        return                      # typed request — stay silent
    presence.play_sound(name, wait=wait)


# ──────────────────────────────────────────────────────────
# THE MODEL
# ──────────────────────────────────────────────────────────
def ask_model(prompt: str) -> str:
    """One short, non-streamed answer from the model ('' if it fails)."""
    return quick_ask(prompt, model=AI_MODEL)


def stream_response(*args, **kwargs) -> str:
    """A streamed model reply (spoken sentence by sentence, or streamed into the
    chat when typed). Returns the reply as written. See streaming_control."""
    request.streaming = True
    try:
        text = streaming_control.stream_response(*args, **kwargs)
    finally:
        request.streaming = False
    if request.parts is not None and text:
        request.parts.append(("block", text))
    return text


def reply_text() -> str:
    """Everything Orion has said for this request, as one message (for the phone).
    Short lines are joined into a paragraph; streamed replies keep their layout."""
    out, para = [], []
    for kind, text in (request.parts or []):
        if kind == "line":
            para.append(text)
        else:
            if para:
                out.append(" ".join(para)); para = []
            out.append(text)
    if para:
        out.append(" ".join(para))
    return "\n\n".join(out).strip()


def reply_length(spoken: int, typed: int) -> int:
    """Sentence limit for a model reply: shorter out loud, longer in chat mode."""
    return typed if request.quiet else spoken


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


# ──────────────────────────────────────────────────────────
# UI BRIDGE
# ──────────────────────────────────────────────────────────
_window = None


def set_window(window):
    global _window
    _window = window


def ui_js(code: str):
    """Run JavaScript in the UI."""
    if _window:
        try:
            _window.evaluate_js(code)
        except Exception as e:
            print(f"[UI] JS error: {e}")


_ui_status = "idle"     # last status sent to the UI

def ui_set_status(status: str):
    global _ui_status
    _ui_status = status
    ui_js(f'setStatus("{status}")')

def ui_status() -> str:
    return _ui_status

def ui_add_conv(role: str, text: str):
    """Add a line to the Conversation panel. role = 'you' or 'orion'."""
    ui_js(f"addConvEntry({json.dumps(role)}, {json.dumps(text)})")

def ui_show_transcript(text: str):
    ui_js(f'showTranscript({json.dumps(plain_text(text))})')

def show_widget(widget_type: str, data=None):
    """Spawn or update a named widget (see the widget types in orion_ui.html)."""
    ui_js(f"showWidget({json.dumps(widget_type)}, {json.dumps(data)})")

def hide_widget(widget_type: str):
    ui_js(f"hideWidget({json.dumps(widget_type)})")

_closed_at: dict[str, float] = {}

def widget_closed(widget_type: str):
    """Called by the UI whenever a widget closes (✕, replaced, or by voice)."""
    _closed_at[widget_type] = time.time()

def widget_closed_at(widget_type: str) -> float:
    """When that widget last closed (0 if never) — e.g. so music knows you ✕'d it."""
    return _closed_at.get(widget_type, 0.0)

def show_card(title: str, text, seconds: int | None = None, id: str | None = None,
              code: str | None = None):
    """A simple info card for skills that don't have their own widget.
    `text` is a string, or a list of strings shown as separate lines.
    Each skill gets its own card (several can be open at once); showing the same
    one again updates it in place. `id` names the card, and defaults to the start
    of the title ("Inbox · 5 unread" → "inbox"). `code` adds a code box.
    It stays until closed — or pass `seconds` to have it tidy itself away."""
    lines = text if isinstance(text, list) else [text]
    data = {"title": title, "lines": [str(l) for l in lines],
            "id": id or title.split("·")[0].strip().lower().replace(" ", "_")}
    if seconds:
        data["seconds"] = seconds
    if code:
        data["code"] = code
    show_widget("card", data)


def clear_widgets():
    """Close every widget on screen."""
    ui_js("clearWidgets()")

# Older names, still used in places
ui_show_widget = show_widget
ui_hide_widget = hide_widget

def ui_update_news(items: list):
    ui_js(f"updateNewsList({json.dumps(items)})")

def ui_update_sys_stats(cpu: float, mem: float, bat: float):
    ui_js(f"updateSysStats({cpu:.1f}, {mem:.1f}, {bat:.1f})")

def ui_update_timers(timers: list):
    ui_js(f"updateTimerList({json.dumps(timers)})")

def ui_update_todo(tasks: list):
    ui_js(f"updateTodoList({json.dumps(tasks)})")

def ui_update_calendar(events: list):
    ui_js(f"updateCalendarList({json.dumps(events)})")

def ui_update_weather(data: dict):
    ui_js(f"updateWeather({json.dumps(data)})")

def ui_update_nowplay(data: dict):
    """Update the Now Playing widget in place (only if it's open)."""
    ui_js(f"updateNowPlaying({json.dumps(data)})")

def ui_update_memory():
    """Refresh the Memory widget if it's open."""
    ui_js(f"updateMemory({json.dumps(memory.all_memories())})")

def ui_set_ear_mode(mode: str):
    """'offline' shows OFFLINE EAR in the bottom strip; 'online' hides it."""
    ui_js(f"setEarMode({json.dumps(mode)})")

def ui_set_voice_mode(mode: str):
    """'backup' shows BACKUP VOICE in the bottom strip; 'edge' hides it."""
    ui_js(f"setVoiceMode({json.dumps(mode)})")

def ui_set_mode(mode: str):
    """'chat' or 'workspace'."""
    ui_js(f"setMode({json.dumps(mode)})")

_last_stream = 0.0

def ui_stream_text(text_so_far: str):
    """The reply as it's being written. Typed requests stream it word by word
    into the chat; spoken ones show it under the orb as before."""
    global _last_stream
    if not (request.quiet and request.reply_log is not None):
        ui_show_transcript(text_so_far)
        return
    now = time.monotonic()
    if now - _last_stream < 0.04:          # ~25 updates a second is plenty
        return
    _last_stream = now
    ui_js(f"chatStream({json.dumps(text_so_far)})")

def ui_chat_done():
    """A typed request has been handled — hide the typing dots."""
    ui_js("chatDone()")

def ui_set_version():
    ui_js(f"document.getElementById('version-tag').textContent = "
          f"{json.dumps('ORION MK2 · v' + VERSION)}")