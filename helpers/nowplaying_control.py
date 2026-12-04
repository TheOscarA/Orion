"""
nowplaying_control.py — Windows SMTC Now Playing for ORION MK2
────────────────────────────────────────────────────────────────
Reads current media info from the Windows System Media Transport
Controls — the same interface the taskbar media widget uses.
Works with Spotify, Chrome, YouTube Music, any app that registers
a media session with Windows.

pip install winrt-runtime winrt-Windows.Media.Control
            winrt-Windows.Foundation winrt-Windows.Foundation.Collections
            winrt-Windows.Storage winrt-Windows.Storage.Streams
────────────────────────────────────────────────────────────────
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError as _Timeout
from dataclasses import dataclass

# Windows' media controls must always be asked from the SAME thread. Asking from
# a second thread (e.g. "what's playing" while the widget watcher is running)
# makes Windows raise RPC_E_WRONG_THREAD (0x8001010e) — harmless, but it shows
# up as a scary "Windows fatal exception" dump in the log. So every question
# goes through this one worker thread, with one event loop.
_winrt_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="winrt")
_loop = None


@dataclass
class NowPlayingInfo:
    title:   str
    artist:  str
    album:   str
    app:     str       # source app e.g. "Spotify", "Chrome"
    playing: bool


class NowPlayingError(Exception):
    pass


async def _get_info_async() -> NowPlayingInfo | None:
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )
    except ImportError:
        raise NowPlayingError(
            "winrt packages not installed. Run: "
            "pip install winrt-runtime winrt-Windows.Media.Control "
            "winrt-Windows.Foundation winrt-Windows.Foundation.Collections "
            "winrt-Windows.Storage winrt-Windows.Storage.Streams"
        )

    manager  = await Manager.request_async()
    session  = manager.get_current_session()

    if not session:
        return None

    # Get playback status
    info    = session.get_playback_info()
    playing = (
        info.playback_status.value == 4   # 4 = Playing in WinRT enum
        if info else False
    )

    # Get media properties
    try:
        props = await session.try_get_media_properties_async()
    except Exception:
        return None

    if not props:
        return None

    # Source app ID e.g. "Spotify.exe" or browser
    app_id = session.source_app_user_model_id or ""
    if "spotify" in app_id.lower():
        app = "Spotify"
    elif "chrome" in app_id.lower():
        app = "Chrome"
    elif "firefox" in app_id.lower():
        app = "Firefox"
    elif "msedge" in app_id.lower():
        app = "Edge"
    elif "youtube" in app_id.lower():
        app = "YouTube"
    else:
        # Trim to just the exe name
        app = app_id.split("!")[-1].replace(".exe", "").strip() or "Unknown"

    return NowPlayingInfo(
        title   = props.title   or "Unknown Title",
        artist  = props.artist  or "Unknown Artist",
        album   = props.album_title or "",
        app     = app,
        playing = playing,
    )


def _ask_here() -> NowPlayingInfo | None:
    """Runs on the winrt thread only."""
    global _loop
    if _loop is None:
        _loop = asyncio.new_event_loop()
    return _loop.run_until_complete(_get_info_async())


def get_now_playing(timeout: float = 10) -> NowPlayingInfo | None:
    """
    Synchronously fetch the current media session info (safe from any thread).
    Returns None if nothing is playing.
    Raises NowPlayingError if winrt is not installed or Windows doesn't answer.
    """
    try:
        return _winrt_thread.submit(_ask_here).result(timeout=timeout)
    except NowPlayingError:
        raise
    except _Timeout:
        raise NowPlayingError("Windows didn't answer in time")
    except Exception as e:
        raise NowPlayingError(f"Could not read media session: {e}") from e


def format_now_playing_speech(info: NowPlayingInfo) -> str:
    """Turn a NowPlayingInfo into a natural spoken sentence."""
    status = "playing" if info.playing else "paused"
    if info.artist and info.artist != "Unknown Artist":
        return f"Currently {status}: {info.title} by {info.artist} on {info.app}."
    return f"Currently {status}: {info.title} on {info.app}."