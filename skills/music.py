"""
Music controls and the Now Playing widget.

Uses the Windows media keys (same as the ⏯ ⏭ ⏮ keys on a keyboard),
so commands are instant and don't steal focus by switching to Spotify.
They control whatever is playing — Spotify, YouTube in Chrome, etc.
Spotify is only opened when "play" is said and it isn't running yet.
Liking a song is the one exception: it briefly brings Spotify to the front
to press its own like shortcut, then puts your window back.
"""
import time
from threading import Event, Thread

import psutil
import pyautogui

import helpers.nowplaying_control as nowplaying_control
from orion import skill, say, show_widget, hide_widget, remember_exchange, \
    ui_show_transcript, ui_update_nowplay, widget_closed_at
from helpers.application_control import open_application
from helpers.nowplaying_control import get_now_playing, format_now_playing_speech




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


def _spotify_window():
    """Spotify's main window handle, or None if it isn't open (or only in the tray)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32

    pids = set()
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == "spotify.exe":
                pids.add(p.pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if not pids:
        return None

    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _check(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(_check, 0)
    return found[0] if found else None


def _bring_to_front(hwnd) -> bool:
    """Focus a window. Holding Alt lets Windows allow the switch from the background."""
    import ctypes
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)          # SW_RESTORE
    pyautogui.keyDown("alt")
    try:
        user32.SetForegroundWindow(hwnd)
    finally:
        pyautogui.keyUp("alt")
    time.sleep(0.4)
    return user32.GetForegroundWindow() == hwnd


# ── Now Playing widget ────────────────────────────────────
# Watches what's playing (Spotify, YouTube in Chrome… anything Windows'
# media controls know about) and keeps the widget in step:
#   • appears when music starts — even if you pressed play yourself
#   • updates in place when the song changes
#   • hides after NOWPLAY_PAUSED_HIDE seconds paused, or when nothing's playing
#   • ✕ it (or another widget takes its spot) and it stays away until the next song
WATCH_NOW_PLAYING   = True   # False = only show the widget after a music command
NOWPLAY_START_DELAY = 20     # let Orion finish starting up before watching
NOWPLAY_POLL        = 1.5    # seconds between checks
NOWPLAY_PAUSED_HIDE = 60     # hide after this long paused
NOWPLAY_FORCE_SHOW  = 15     # after a music command, show it this long even if paused

_force = Event()             # a music command just ran — show it now


def _now_playing_quiet():
    try:
        return get_now_playing()          # same winrt thread as everything else
    except Exception:
        return None


def _nowplay_watch(generation: int):
    shown, shown_at, last, dismissed = False, 0.0, None, None
    paused_since, force_until = None, 0.0
    started = time.time()
    while getattr(nowplaying_control, "_watch_generation", 0) == generation:
        now = time.time()
        if not WATCH_NOW_PLAYING and not _force.is_set():
            time.sleep(NOWPLAY_POLL)
            continue
        if now - started < NOWPLAY_START_DELAY and not _force.is_set():
            time.sleep(NOWPLAY_POLL)
            continue
        if _force.is_set():
            _force.clear()
            dismissed, force_until = None, now + NOWPLAY_FORCE_SHOW
        info = _now_playing_quiet()
        if info is None:
            if shown:
                hide_widget("nowplay")
            shown, last, paused_since = False, None, None
        else:
            track = (info.title, info.artist)
            paused_since = None if info.playing else (paused_since or now)
            if shown and widget_closed_at("nowplay") > shown_at:
                shown, dismissed = False, track          # you closed it — leave this song alone
            if dismissed and track != dismissed and info.playing:
                dismissed = None                         # a new song — fair game again
            want = dismissed is None and (
                info.playing
                or now < force_until
                or (shown and paused_since and now - paused_since < NOWPLAY_PAUSED_HIDE))
            data = _nowplay_data(info)
            if want and not shown:
                show_widget("nowplay", data)
                shown, shown_at, last = True, time.time(), data
            elif want and data != last:
                ui_update_nowplay(data)                  # new song / paused — update in place
                last = data
            elif not want and shown:
                hide_widget("nowplay")
                shown = False
        time.sleep(NOWPLAY_POLL)


def _start_watching():
    # A fresh watcher each time this file loads ("reload skills" stops the old one)
    nowplaying_control._watch_generation = getattr(nowplaying_control, "_watch_generation", 0) + 1
    Thread(target=_nowplay_watch, args=(nowplaying_control._watch_generation,), daemon=True).start()


def _nowplay_data(info) -> dict:
    return {
        "track":  info.title,
        "artist": f"{info.artist} · {info.app}" if info.app else info.artist,
        "paused": not info.playing,
    }


def show_nowplay_widget(delay: float = 0):
    """After a music command: show the widget even if you'd closed it."""
    _force.set()


_start_watching()


# ── Skills ────────────────────────────────────────────────
@skill(group="music", description="""
    Play or resume whatever is currently queued in Spotify. NO arguments.
    ONLY use when the user says play/resume/unpause with NO specific genre or artist.
    e.g. "play music", "resume", "unpause", "continue playing"
    NEVER use for genre/artist requests like "play jazz" — use cmd_search_youtube instead.
    """, fast=[r"(?:play|resume|unpause)(?: the| some)?(?: music| song)?|continue (?:playing|the music)"])
def cmd_play_music():
    info = _now_playing()
    if info and info.playing:
        say("Music is already playing, sir.")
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


@skill(group="music", description="Pause music on Spotify.",
       fast=[r"pause(?: it| the| this)?(?: music| song)?|stop the (?:music|song)"])
def cmd_pause_music():
    info = _now_playing()
    if info and not info.playing:
        ui_show_transcript("Music is already paused.")
        return
    ui_show_transcript("Pausing music.")
    pyautogui.press("playpause")
    show_nowplay_widget(0.5)


@skill(group="music", description="Skip to the next song on Spotify.",
       fast=[r"skip(?: it| this| the)?(?: song| track)?|(?:play )?(?:the )?next (?:song|track)"])
def cmd_skip_song():
    ui_show_transcript("Skipping song.")
    pyautogui.press("nexttrack")
    show_nowplay_widget()


@skill(group="music", description="Go back to the previous song on Spotify.",
       fast=[r"(?:play )?(?:the )?(?:previous|last) (?:song|track)|go back(?: a| one)?(?: song| track)?"])
def cmd_previous_song():
    # First press restarts the current song, second goes back a track
    ui_show_transcript("Playing previous song.")
    pyautogui.press("prevtrack")
    time.sleep(0.3)
    pyautogui.press("prevtrack")
    show_nowplay_widget()


@skill(group="music", description="Restart the current song from the beginning.",
       fast=[r"restart (?:the|this) (?:song|track)|(?:play )?(?:this|the) song (?:again|from the (?:start|beginning))"
             r"|start (?:the|this) song (?:again|over)"])
def cmd_restart_song():
    ui_show_transcript("Restarting song.")
    pyautogui.press("prevtrack")
    show_nowplay_widget(0.5)


@skill(group="music", description="""
    Like (add to Liked Songs) the song currently playing in Spotify. NO arguments.
    It toggles Spotify's heart, so on an already-liked song it unlikes it.
    Only works for Spotify, not YouTube or other apps.
    NOT for asking what's playing — use cmd_now_playing for that.
    """, examples=["like this song", "add this to my liked songs", "heart this track on Spotify"],
    fast=[r"(?:like|heart) (?:this|the) (?:song|track)(?: on spotify)?"
          r"|(?:add|save) (?:this|the) (?:song|track) to (?:my )?liked songs"])
def cmd_like_song():
    try:
        import ctypes
        info = _now_playing()
        if not info or (info.app or "").lower() != "spotify":
            say("I can only like songs that are playing in Spotify, sir.")
            return
        hwnd = _spotify_window()
        if not hwnd:
            say("I can't find Spotify's window, sir. It may be tucked away in the tray.")
            return
        user32 = ctypes.windll.user32
        previous = user32.GetForegroundWindow()
        was_minimised = bool(user32.IsIconic(hwnd))
        if not _bring_to_front(hwnd):
            say("Spotify wouldn't come to the front, so I couldn't like it, sir.")
            return
        pyautogui.hotkey("alt", "shift", "b")      # Spotify's own like / unlike shortcut
        time.sleep(0.3)
        if was_minimised:
            user32.ShowWindow(hwnd, 6)             # SW_MINIMIZE — put it back how it was
        if previous and previous != hwnd:
            _bring_to_front(previous)
        else:
            pyautogui.hotkey("alt", "tab")
        msg = f"Liked {info.title}, sir. If it was already liked, that will have unliked it."
        ui_show_transcript(msg)
        say(msg)
        remember_exchange("Like this song on Spotify.", msg)
    except Exception as e:
        print(f"[Music] Like song failed: {e}")
        say("I couldn't like that song, sir.")


@skill(group="music", description="""
    Say what song is playing and show the Now Playing widget.
    e.g. "what's playing", "what song is this", "who sings this"
    """, fast=[r"what(?:'s| is) (?:this |the )?(?:song|track|playing)(?: called| right now| now)?"
               r"|what song is (?:this|playing)|who (?:sings|is singing) (?:this|it)|what am i listening to"])
def cmd_now_playing():
    info = _now_playing()
    if not info:
        say("Nothing seems to be playing at the moment, sir.")
        return
    msg = format_now_playing_speech(info)
    ui_show_transcript(msg)
    show_nowplay_widget(0)
    say(msg)
    remember_exchange("What song is playing?", msg)
