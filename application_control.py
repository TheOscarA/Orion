"""
application_control.py — opening and closing apps for ORION MK2
────────────────────────────────────────────────────────────
Opening: asks Windows for the list of installed apps (the same list as the
Start menu, via PowerShell's Get-StartApps) and launches the closest match.
The list is fetched in the background at startup and fetched AGAIN whenever
an app can't be found — so something you installed a minute ago still opens
first time. (AppOpener only ever made its list once.)

Closing: still uses AppOpener.

Nicknames: add your own to ALIASES below ("vs code" -> "visual studio code").
────────────────────────────────────────────────────────────
"""

import difflib
import json
import re
import subprocess
import time
from threading import Lock, Thread

# What you might say -> the app's name in the Start menu
ALIASES = {
    "chrome": "google chrome",
    "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
    "word": "word", "excel": "excel", "powerpoint": "powerpoint",
    "file explorer": "file explorer", "explorer": "file explorer", "files": "file explorer",
    "settings": "settings", "calculator": "calculator", "notepad": "notepad",
    "task manager": "task manager", "terminal": "terminal", "command prompt": "command prompt",
}

_apps: dict[str, str] = {}       # lowercase name -> AppID
_names: dict[str, str] = {}      # lowercase name -> name as Windows shows it
_fetched_at = 0.0
_lock = Lock()
REFRESH_AT_MOST_EVERY = 10       # seconds — don't re-ask Windows on every miss


def _fetch() -> bool:
    """Ask Windows for the installed apps. True if it worked."""
    global _apps, _names, _fetched_at
    try:
        # PowerShell answers in the old Windows character set unless told
        # otherwise — app names with © or ™ broke reading it — so ask for
        # UTF-8, and swap anything odd that still slips through.
        out = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
             "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        data = json.loads(out or "[]")
        if isinstance(data, dict):
            data = [data]
        apps = {d["Name"].strip().lower(): d["AppID"] for d in data if d.get("Name") and d.get("AppID")}
        if apps:
            _apps, _names = apps, {d["Name"].strip().lower(): d["Name"].strip() for d in data if d.get("Name")}
            _fetched_at = time.time()
            print(f"[Apps] {len(apps)} apps found")
            return True
    except Exception as e:
        print(f"[Apps] Couldn't list apps: {type(e).__name__}: {e}")
    return False


def _refresh(force: bool = False):
    with _lock:
        if force and time.time() - _fetched_at < REFRESH_AT_MOST_EVERY:
            return
        if force or not _apps:
            _fetch()


def _find(name: str) -> str | None:
    """The installed app that best matches what you said (lowercase key), or None."""
    want = re.sub(r"[^a-z0-9+ ]", " ", name.lower()).strip()
    want = re.sub(r"^(?:the|my)\s+|\s+(?:app|application|program)$", "", want).strip()
    want = ALIASES.get(want, want)
    if not want:
        return None
    if want in _apps:
        return want
    starts = [k for k in _apps if k.startswith(want)]            # "spotify" -> "spotify"
    if starts:
        return min(starts, key=len)
    words = [k for k in _apps if re.search(rf"\b{re.escape(want)}\b", k)]   # "word" -> "microsoft word"
    if words:
        return min(words, key=len)
    close = difflib.get_close_matches(want, list(_apps), n=1, cutoff=0.75)
    return close[0] if close else None


def open_application(app_name: str) -> str | None:
    """Open an app. Returns its name as Windows shows it, or None if not found."""
    _refresh()
    key = _find(app_name)
    if key is None:                                   # maybe it's new — ask Windows again
        _refresh(force=True)
        key = _find(app_name)
    if key is None:
        print(f"[Apps] No app matching {app_name!r}")
        return None
    subprocess.Popen(["explorer", f"shell:AppsFolder\\{_apps[key]}"])
    print(f"[Apps] Opening {_names.get(key, key)}")
    return _names.get(key, key)


def close_application(app_name: str):
    try:
        from AppOpener import close
        close(app_name, match_closest=True, output=False)
    except Exception as e:
        print(f"Failed to close {app_name}: {e}")


# Get the list ready in the background, so the first "open …" is instant
Thread(target=_refresh, daemon=True).start()