"""
ORION MK2 — browser_grab.py
────────────────────────────────────────────────────────────
Grabs what's open in your web browser, for "summarise this page":

  1. Finds your browser window — the one you used most recently (Chrome,
     Edge, Firefox, Brave, Opera, Vivaldi). Orion's own window is often in
     front (e.g. you typed in chat mode), so it can't just use whatever's
     on top.
  2. Brings it forward and copies the page's TEXT (Ctrl+A, Ctrl+C) and its
     ADDRESS (Ctrl+L, Ctrl+C, Esc).
  3. Puts your clipboard back how it was (text only — if you'd copied an
     image, that's lost) and puts the window you were using back in front.

The page text is copied too because Orion can't fetch pages that need you
logged in, or that build themselves with JavaScript — but he can read what
you can see. Side effect: the page is briefly highlighted (Ctrl+A); click
anywhere on it to clear that.

Windows only.
────────────────────────────────────────────────────────────
"""

import ctypes
import os
import time
from ctypes import wintypes

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe",
            "opera_gx.exe", "vivaldi.exe", "arc.exe", "librewolf.exe", "waterfox.exe"}

KEY_PAUSE = 0.12            # seconds between keypresses — browsers need a moment


class GrabError(Exception):
    pass


# ──────────────────────────────────────────────────────────
# WINDOWS
# ──────────────────────────────────────────────────────────
if os.name == "nt":
    user32   = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL


def _process_name(hwnd) -> str:
    import psutil
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name().lower()
    except Exception:
        return ""


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def find_browser():
    """(window handle, title) of the browser you used most recently, or None."""
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        # EnumWindows goes front-to-back, so the first browser is the latest one used
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0 \
                and _process_name(hwnd) in BROWSERS:
            found.append(hwnd)
            return False
        return True
    user32.EnumWindows(each, 0)
    return (found[0], _title(found[0])) if found else None


def _bring_forward(hwnd) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                     # SW_RESTORE
    # Windows only lets the app you're using steal focus; tapping Alt counts
    VK_MENU, EXTENDED, KEYUP = 0x12, 0x1, 0x2
    user32.keybd_event(VK_MENU, 0, EXTENDED, 0)
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(VK_MENU, 0, EXTENDED | KEYUP, 0)
    for _ in range(10):
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False


# ──────────────────────────────────────────────────────────
# CLIPBOARD (text)
# ──────────────────────────────────────────────────────────
CF_UNICODETEXT = 13


def _open_clipboard() -> bool:
    for _ in range(20):                                # another app may have it for a moment
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def clipboard_get() -> str | None:
    if not _open_clipboard():
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else None
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def clipboard_set(text: str | None):
    if not _open_clipboard():
        return
    try:
        user32.EmptyClipboard()
        if text is None:
            return
        data = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(data)
        h = kernel32.GlobalAlloc(0x0002, size)         # GMEM_MOVEABLE
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        user32.CloseClipboard()


def _copy(*keys) -> str:
    """Press a shortcut, then Ctrl+C, and return what got copied ('' if nothing)."""
    import pyautogui
    clipboard_set("")
    if keys:
        pyautogui.hotkey(*keys)
        time.sleep(KEY_PAUSE)
    pyautogui.hotkey("ctrl", "c")
    for _ in range(10):
        time.sleep(KEY_PAUSE / 2)
        got = clipboard_get()
        if got:
            return got
    return ""


# ──────────────────────────────────────────────────────────
# THE GRAB
# ──────────────────────────────────────────────────────────
def grab_page() -> dict:
    """
    {"url": ..., "text": ..., "title": ..., "browser": ...} for the page open in your
    browser. Raises GrabError with a sir-friendly reason if it can't.
    """
    if os.name != "nt":
        raise GrabError("I can only do that on Windows, sir.")
    import pyautogui

    found = find_browser()
    if not found:
        raise GrabError("I can't see a browser window open, sir.")
    hwnd, title = found
    you_were_using = user32.GetForegroundWindow()
    saved = clipboard_get()

    try:
        if not _bring_forward(hwnd):
            raise GrabError("Windows wouldn't let me switch to your browser, sir. "
                            "Click on it once and ask me again.")
        time.sleep(0.25)
        text = _copy("ctrl", "a")                      # what's on the page (focus is usually there)
        url  = _copy("ctrl", "l").strip()              # the address bar
        pyautogui.press("esc")
        time.sleep(KEY_PAUSE)
        pyautogui.press("esc")
    finally:
        clipboard_set(saved)                           # your clipboard back how it was
        if you_were_using and you_were_using != hwnd:
            _bring_forward(you_were_using)             # and the window you were using

    if text.strip() == url:                            # Ctrl+A grabbed the address, not the page
        text = ""
    if not url.lower().startswith(("http://", "https://")):
        url = ""                                       # e.g. a new tab or the settings page
    title = title.rsplit(" - ", 1)[0].strip()          # "Black Holes - NASA Science - Google Chrome"
    return {"url": url, "text": text.strip(), "title": title, "browser": _process_name(hwnd)}
