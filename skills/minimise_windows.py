"""Minimise windows: the one in front, every window of one app, or all of them."""
import os
import re

from orion import skill, say

SW_MINIMIZE = 6
_SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
_FOREGROUND = {"", "this", "that", "it", "current", "active", "front", "this one", "current one"}
_SELF = {"orion", "yourself", "you", "your", "your own"}
# What sir might say -> the program's .exe name (without .exe)
_ALIASES = {
    "vs code": "code", "vscode": "code", "visual studio code": "code",
    "file explorer": "explorer", "files": "explorer", "folder": "explorer",
    "word": "winword", "powerpoint": "powerpnt", "edge": "msedge",
    "task manager": "taskmgr", "terminal": "windowsterminal",
}


def _user32():
    """A private user32 handle with proper 64-bit types (doesn't touch other skills' settings)."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    u.GetWindow.restype = wintypes.HWND
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsIconic.argtypes = [wintypes.HWND]
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    return u


def _cloaked(hwnd) -> bool:
    """True for windows Windows keeps hidden (suspended Store apps, other desktops)."""
    try:
        import ctypes
        from ctypes import wintypes
        val = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd), 14, ctypes.byref(val), ctypes.sizeof(val))  # DWMWA_CLOAKED
        return bool(val.value)
    except Exception:
        return False


def _windows(u):
    """(hwnd, pid, title) for every normal, visible, not-yet-minimised top-level window."""
    import ctypes
    from ctypes import wintypes
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _check(hwnd, _):
        try:
            if not hwnd or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
                return True
            if u.GetWindow(hwnd, 4):                      # GW_OWNER: dialogs, popups
                return True
            n = u.GetWindowTextLengthW(hwnd)
            if n == 0:
                return True
            cls = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(hwnd, cls, 256)
            if cls.value in _SKIP_CLASSES or _cloaked(hwnd):
                return True
            title = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, title, n + 1)
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append((hwnd, pid.value, title.value))
        except Exception:
            pass
        return True

    u.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    u.EnumWindows(WNDENUMPROC(_check), 0)
    return found


def _proc_name(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(pid).name().lower().removesuffix(".exe")
    except Exception:
        return ""


def _clean(name: str) -> str:
    want = re.sub(r"[^a-z0-9+ ]", " ", (name or "").lower())
    want = re.sub(r"\s+", " ", want).strip()
    want = re.sub(r"^(?:the|my)\s+", "", want)
    want = re.sub(r"\s*\b(?:window|windows|app|application|program)$", "", want).strip()
    return want


@skill(
    group="system",
    description="""
    Minimise a window (hide it to the taskbar). app_name = which app, e.g. "spotify",
    "chrome"; leave it empty for the window in front ("minimise this"). Use "orion"
    if sir means Orion's own window. Every window of that app is minimised.
    Does NOT close or quit apps (that's cmd_close_app), and doesn't show all
    windows (that's cmd_show_windows). For everything at once use cmd_minimise_all.
    """,
    examples=["minimise Spotify", "minimise this window", "minimise Chrome for me",
              "pop Word down to the taskbar"],
    fast=[r"minimi[sz]e (?:(?:this|the|my) )?(?:(?:current|active) )?window",
          r"minimi[sz]e (?:this|that|it)"],
)
def cmd_minimise_window(app_name: str = ""):
    try:
        u = _user32()
        want = _clean(app_name)
        me = os.getpid()

        if want in _FOREGROUND:
            hwnd = u.GetForegroundWindow()
            if not hwnd:
                say("There's no window in front to minimise, sir.")
                return
            import ctypes
            cls = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(hwnd, cls, 256)
            if cls.value in _SKIP_CLASSES:
                say("There's no window in front to minimise, sir.")
                return
            u.ShowWindow(hwnd, SW_MINIMIZE)
            say("Minimised, sir.")
            return

        wins = _windows(u)
        if want in _SELF:
            targets = [w for w in wins if w[1] == me]
        else:
            exe = _ALIASES.get(want, want).replace(" ", "")
            word = re.compile(rf"\b{re.escape(want)}\b")
            targets = []
            for hwnd, pid, title in wins:
                if pid == me:
                    continue
                proc = _proc_name(pid)
                if (proc and (proc == exe or (len(exe) >= 3 and proc.startswith(exe)))) \
                        or word.search(title.lower()):
                    targets.append((hwnd, pid, title))

        if not targets:
            say(f"I can't see an open {app_name or 'window'} to minimise, sir.")
            return
        for hwnd, _, _ in targets:
            u.ShowWindow(hwnd, SW_MINIMIZE)
        name = "myself" if want in _SELF else app_name.strip()
        say(f"Minimised {name}, sir.")
    except Exception as e:
        print(f"[minimise_windows] {type(e).__name__}: {e}")
        say("I couldn't minimise that, sir.")


@skill(
    group="system",
    description="""
    Minimise every open window at once (Orion's own window stays up). Use when sir
    wants all his windows minimised. Not for one app (that's cmd_minimise_window),
    and it doesn't close anything.
    """,
    examples=["minimise everything", "minimise all my windows", "minimise all of them"],
    fast=[r"minimi[sz]e (?:everything|all(?: (?:of )?(?:my |the )?(?:open )?windows)?|all of them)"],
)
def cmd_minimise_all():
    try:
        u = _user32()
        me = os.getpid()
        targets = [w for w in _windows(u) if w[1] != me]
        if not targets:
            say("Everything's already minimised, sir.")
            return
        for hwnd, _, _ in targets:
            u.ShowWindow(hwnd, SW_MINIMIZE)
        say("All windows minimised, sir.")
    except Exception as e:
        print(f"[minimise_windows] {type(e).__name__}: {e}")
        say("I couldn't minimise the windows, sir.")
